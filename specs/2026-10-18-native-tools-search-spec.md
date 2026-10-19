# Native tools — Search, completion, and fuzzy migration

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `d52cd0a4e00` (all source lines below cite this revision)
**Concept owners:** `docs/native-tools-concept.md` v0.6 (APPROVED), NT-I1,
NT-I2, NT-I5, NT-I6, NT-I7, NT-I9; `docs/composer-concept.md` CC-12 (ASSIST
single write site `_resolve_assist()`)
**Addresses:** NT-S; FILE_LIST and FUZZY_FILTER on the host plane; migration
steps 3 (host consumers), 5, 6
**Test file:** `tests/native_tools/test_search.py` (proposed)
**Estimated tests:** 13

## Summary

Move the host search and completion consumers to typed registry calls while
preserving path identity and request cancellation, and replace `fuzzy_rank`
with fzf.

## Scope and owners

Own the FILE_LIST and FUZZY_FILTER payload adapters and the migration of their
host consumers. Depend on the registry and bench specs. Keep each caller's
result limits, insertion text, metadata, cache policy, and public response
shape, except for the changes in "Decisions". Do not change composer MODE,
KIND, or ASSIST vocabulary.

Out of scope: `tools/file_operations.py` (`_search_files`, `_search_content`)
and the CONTENT_SEARCH adapters. Agent search runs in the environment plane.
Only `HostExecutor` defines `bounded_cleanup` (`execution.py:117`), so every
environment call returns `unsupported_executor` before any probe
(`registry.py:152`), and NT-I7 keeps the existing path. Migrating it now would
add code that no call reaches. The [set index](2026-10-18-native-tools-index.md)
records this gap; a later spec owns it once an environment executor claims
bounded cleanup.

The set index owns cross-spec execution and coverage. Concept v0.6 is APPROVED;
this child's own review status gates its implementation. Unrelated dirty TUI
files are not acceptance evidence.

## NT-S — Search, completion, and fuzzy migration

### Problem

Host consumers run binaries or Python walks on their own:

- `hermes_cli/commands.py:1566` `_get_project_files` probes rg and fd with
  `shutil.which` and `subprocess.run`, keeps 5000 paths, and caches them for
  5 seconds (`:1573`). `_fuzzy_file_completions` (`:1652`) consumes it.
- `agent/context_references.py:477` `_rg_files` runs `rg --files`; on any
  failure it returns `None`, and `_iter_visible_entries` (`:446`) walks with
  `os.walk`.
- `hermes_cli/tui/path_search.py:119` walks files with a fixed ignore set
  (`:140`), prefilters names by substring (`:165`), and posts 512-item `Batch`
  messages with a first-batch target under 50 ms (`:128`).

`hermes_cli/tui/fuzzy.py:32` `fuzzy_rank` ranks contiguous substrings only. Its
callers run on the event loop: `input/_autocomplete.py:94` (slash), `:109`
(slash suggestion), `:175` (skill), `input/_path_completion.py:312` (path), and
`hermes_cli/tui/perf.py:123`. The `widgets/overlays.py:73` and `:78`
`TurnCandidate` docstring names it. `scripts/perf_report.py:208` and `:241`
benchmark it.

### Decisions

The user decided the following on 2026-10-19:

- TUI path completion uses `.gitignore`-aware FILE_LIST membership. This
  is the intended change of migration step 6. The fixed ignore set
  (`path_search.py:140`) and the `search(ignore=)` parameter are removed; no
  caller passes `ignore` (`_path_completion.py:253`).
- The 4096 raw-candidate cap (`_path_completion.py:309`) is removed. Every
  listed path goes to fzf; the output limit of 200 stays.
- Match spans come from a highlight-only locator (see FUZZY_FILTER). It never
  filters or ranks, so fzf stays the only matcher (concept decision "fzf
  replaces fuzzy_rank; no Python matcher").

The following rules come from approved owners and need no further decision:

- An installed fzf that fails is a backend failure, never the degraded filter
  (NT-I5: "The degraded filter runs only when no fzf binary is available").
- Hidden paths stay listed for TUI completion, as today; the TUI request sets
  `hidden=True`.
- CLI @ completion uses the Python adapter when rg and fd are missing. Today it
  returns `[]` (`commands.py:1566`), which breaks NT-I1 ("A missing binary never
  disables a feature").

TUI membership changes in these ways, and in no other:

- Paths matched by ignore files (see "Ignore sources") leave the list.
- Paths under `node_modules`, `__pycache__`, `.venv`, `dist`, or `build` that no
  ignore file matches join it.
- Symbolic links and special files leave the list; today the walker lists every
  non-directory entry (`path_search.py:216`). rg and fd list regular files only
  without `-L`; the Python adapter lists `os.DirEntry.is_file(follow_symlinks=False)`
  entries only.
- Any path with a component named `.git`, file or directory, stays excluded.
  rg `-g !.git` and fd `--exclude .git` already exclude a nested `sub/.git`
  file; the Python adapter skips every entry named `.git`.

Prefilters are removed so noncontiguous queries reach fzf: the substring check
at `path_search.py:165`, and the `startswith` checks for slash (`_autocomplete.py:89`)
and skill (`:171`) candidates. `search(match_query=)` stays; it is the fzf
query. The "Did you mean" branch (`_autocomplete.py:106-112`) is deleted: it
ranked the same full command set that the main call now ranks, so it can never
find a match the main call missed. An empty main result shows
`Unknown command: /{fragment}`, as the branch does today without a suggestion.

Concept recommendations (this spec does not edit the concept):

- `docs/native-tools-concept.md:293` says only step 5 changes behavior on
  purpose. Step 6 now changes TUI membership on purpose too.
- NT-I5 says the degraded filter runs "only when no fzf binary is available".
  The degraded filter also runs when the user sets `fuzzy_filter: degraded` and
  on hosts without bounded cleanup, where NT-F7 skips native descriptors.
  Recommend that NT-I5 name both cases.

### Process registry

The registry spec defines `Registry` but no process-wide instance, and
`hermes native status` builds its own (`native_tools/cli.py:38`). This spec adds
`process_registry()` to `hermes_cli/native_tools/registry.py`. It creates one
`Registry(settings=load_config().get("native_tools", {}))` per process on first
use under a lock, and every consumer in this spec calls it. One instance per
process is what NT-I2 ("probed at most once per process") needs. Recommend that
the registry spec cite this function as the instance owner.

### FILE_LIST payload contract

This spec owns the FILE_LIST and FUZZY_FILTER payload adapters that
`descriptors.py:1` assigns to consumer specs. Each descriptor sets `validate`,
`build`, and `parse`, or `adapter` for the Python backend. A payload is a frozen
dataclass; `validate` returns `True` only for that type with valid field
values. The Python adapter runs only in the host plane (`planes={"host"}`).

Payload fields:

- `root: str` — `"."`, or a relative path equal to `os.path.normpath(root)`
  that does not start with `./` or `../` and has no trailing `/`. `validate`
  rejects any other value. A consumer normalizes its root first; a consumer with
  an absolute root sets `Context.cwd` to that root and passes `"."`.
- `hidden: bool` — include hidden paths, except anything under `.git/`.
- `sort: "none" | "modified_desc"`.
- `limit: int | None` — at least 1.

`parse` receives only the process output (`registry.py:420`), so it cannot
read the payload. The consumer-side wrapper `file_list(payload, context)` in
`hermes_cli/native_tools/search.py` calls `process_registry().call` and then
applies, in order: the `st_mtime` sort for fd results when
`sort="modified_desc"` (rg sorts with `--sortr`; the Python adapter sorts
itself), then the `limit`. Every consumer calls `file_list`, not
`Registry.call` directly.

Result value: `tuple[str, ...]` of paths relative to `Context.cwd`, decoded with
`os.fsdecode`, without a `./` prefix. For `root="."` the path argument is
omitted, so rg and fd print no prefix; otherwise each path starts with `root/`.

| Backend | argv | Accepted exits |
| --- | --- | --- |
| rg | `--files`, `--null`, [`--hidden`, `-g`, `!.git`], [`--sortr=modified`], [ROOT] | {0, 1} |
| fd | `-t`, `f`, `-0`, [`--hidden`, `--exclude`, `.git`], then `--strip-cwd-prefix=always` for `"."`, else `.`, ROOT | {0} |
| python | in-process walk | not applicable |

Brackets mark optional argv elements; argv runs without a shell (NT-I6). rg
exit 1 means no file and requires empty output, which parses to an empty tuple.
fd exits 0 with no file and uses exit 1 for errors. Output that does not end
with NUL, or rg exit 1 with output, raises `parse_error`; the parser never drops
a record.

Limits: every FILE_LIST and FUZZY_FILTER descriptor keeps the registry
defaults `JOB_SECONDS` (2.0 s) and `JOB_BYTES` (8 MiB) (`execution.py:19-20`).
The Python adapter calls `check_deadline(deadline, context.cancel)` every 100
entries, as the current walker checks cancellation (`path_search.py:161`), so
it ends with `timeout` or `cancelled` instead of an unbounded walk. When every
backend exceeds a limit, the call is not `ok`, and the consumer row in
"Consumer migration" applies. Sorting by `st_mtime` is descending, with ties
ordered by path.

Each `timeout` or `output_limit` counts as a failure, and after
`DEMOTION_FAILURES` (3) failures the registry skips that backend for the rest of
the process (`registry.py:384-387`, `:437`). Three slow walks of a large root
therefore leave TUI completion empty until restart, also for small roots. This
conflicts with NT-I1 and stays open: it needs a registry-spec decision on
whether limit outcomes demote.

### Ignore sources

rg and fd read `.gitignore` files only inside a git work tree. Both also read
`.ignore`, `.git/info/exclude`, and the global git excludes file
(`~/.config/git/ignore`). rg alone reads `.rgignore`; fd alone reads
`.fdignore`. The Python adapter reads, through `pathspec.GitIgnoreSpec`, every
`.gitignore` and `.ignore` from the repository root down to each directory,
plus `.git/info/exclude`, inside a git work tree; outside one, it reads `.ignore`
files only. It does not read `.rgignore`, `.fdignore`, or global excludes. The
bench (NT-I9) reports those three sources as known parity differences.

The executor passes the parent environment to each job, so user configuration
applies: `RIPGREP_CONFIG_PATH` can change rg membership (for example
`--no-ignore`), `~/.config/fd/ignore` adds fd ignore rules, and
`FZF_DEFAULT_OPTS` can change fzf matching (for example `--exact`). This spec
accepts that user configuration as intended. Parity and fuzzy tests unset
`RIPGREP_CONFIG_PATH` and `FZF_DEFAULT_OPTS`.

Parity tests run in a `git init` fixture with `HOME` and `XDG_CONFIG_HOME` set
to empty fixture directories and `GIT_CONFIG_GLOBAL=/dev/null`, and with no
`.rgignore` or `.fdignore` file. With `HOME` and `XDG_CONFIG_HOME` isolated, the
global git excludes file and `~/.config/fd/ignore` are absent. Add `pathspec` as an exact pinned direct dependency in
`pyproject.toml` and `uv.lock`, selected after the release-note review that
AGENTS.md requires.

### Consumer migration

| Consumer | Payload | Ordering kept | Result handling |
| --- | --- | --- | --- |
| `commands._get_project_files` | `root="."`, `hidden=False`, `sort="modified_desc"`, `limit=5000` | mtime descending | `ok`: use the paths, Python included, and keep the 5-second cache. Not `ok`: return `[]`. |
| `context_references._rg_files` | `root` relative to `cwd`, `hidden=False`, `sort="none"`, caller's `limit` | Unordered, as today; tests compare sets | `ok` from rg with at least one path: return the paths. Otherwise return `None`, so `_iter_visible_entries` keeps its `os.walk` fallback. |
| `PathSearchProvider.search` | `root` of the request, `hidden=True`, `sort="none"`, no limit | fzf rank; empty query sorts by `locale.strxfrm(display)` | Any `ok` result, Python included. Not `ok`: post one final empty `Batch` and log a warning. |

`PathSearchProvider` keeps its `Batch` message type. After the FILE_LIST call
returns, the worker posts the result in 512-path batches, then a `final=True`
batch, and checks `Context.cancel` between batches. Textual worker
cancellation does not set `Context.cancel`, so `search()` and `on_unmount`
(`path_search.py:115`) set the stored `Context.cancel` before they cancel the
`path-search` group. The 50 ms first-batch target applies when rg or fd answers;
the Python adapter has no target (NT-I1 allows a slower path).

`on_path_search_provider_batch` (`_path_completion.py:287`) accumulates
non-final batches without ranking. On the `final=True` batch it starts one
`filter_candidates` call for the whole list under the search's generation.
Each completion request with a non-empty query therefore has one FILE_LIST call
and one FUZZY_FILTER call.

When the generation-checked filter result publishes, the handler runs the
steps that run in the batch handler today (`_path_completion.py:314-325`), in
this order: `_push_to_list(ranked)`, then
`_resolve_assist(AssistKind.OVERLAY)` if `_path_overlay_pending`, then
`_set_searching(False)`. A backend failure publishes an empty list through the
same steps. A cancelled or stale result runs none of them.

### FUZZY_FILTER

Payload: `query: str`, `items: tuple[tuple[int, str], ...]` (request ID,
display text), `limit: int`. Result value: `tuple[int, ...]` of request IDs in
fzf rank order, at most `limit`.

fzf argv elements: `--filter`, QUERY, `-i`, `--no-extended`, `--literal`,
`--read0`, `--print0`, `--delimiter`, a one-character TAB string, `--nth`,
`2..`. Stdin holds `ID`, TAB, `DISPLAY`, NUL per item. Accepted exits: {0, 1}.
`-i` keeps today's case-insensitive matching. `--no-extended` keeps spaces and
quotes as literal characters. `--literal` turns off fzf's Latin accent
normalization.
fzf reads `--delimiter` as a regular expression; TAB matches itself. The
`filter_candidates` keeps the first `limit` IDs. `parse` cannot see the request,
so `filter_candidates` checks each output ID against the request; an unknown ID
makes the call a backend failure, as for a `parse_error` attempt.

`fuzzy.py` exposes `filter_candidates(query, candidates, limit, context)`, run
in a worker. Each request numbers its candidates 0..n-1; the ID maps back to the
original candidate object, so duplicate labels, tabs, newlines, and ANSI-like
text cannot change identity. Insertion text comes from the original candidate.

The consumer classifies each `Result` in table order; the first matching row
wins. "fzf attempt" means the `Attempt` in `Result.attempts` whose
`descriptor` is `fzf`.

| Condition | Result |
| --- | --- |
| Empty query | No registry call; `locale.strxfrm(display)` order, `score=0`, `match_spans=()`. |
| Not `ok`, `reason == "cancelled"` | Nothing publishes. |
| Not `ok`, any other reason | Backend failure (below). |
| `ok`, `descriptor == "fzf"`, exit 0 | fzf order; `score = len(result) - index`; spans from the locator. |
| `ok`, `descriptor == "fzf"`, exit 1 | Empty result; no failure reason. |
| `ok`, `descriptor == "degraded"`, no fzf attempt (setting `fuzzy_filter: degraded`), or fzf attempt outcome `missing` or `unsupported_executor` | Degraded filter: case-insensitive substring, input order, `match_spans=()`, one-time `_log.warning` (NT-I5). |
| `ok`, `descriptor == "degraded"`, any other fzf attempt outcome (`exit_error`, `parse_error`, `launch_error`, `timeout`, `output_limit`, `demoted`) | Backend failure (below); the degraded rows are discarded. |

Backend failure: the list shows no rows, the app shows
`self.app._flash_hint("Fuzzy filter failed: fzf", level=_FLASH_WARN)`
(`app.py:32`), and `_log.warning` records the attempts with `exc_info`. The
degraded filter also flashes once per process, at `level=_FLASH_WARN`, with the
message for its cause:

| Cause | Message |
| --- | --- |
| fzf attempt outcome `missing` | `Fuzzy filter degraded: fzf not found` |
| fzf attempt outcome `unsupported_executor` (NT-F7) | `Fuzzy filter degraded: native tools unavailable on this host` |
| No fzf attempt (setting `fuzzy_filter: degraded`) | `Fuzzy filter degraded: set in config` |
`hermes native status` runs in its own process; it reports what its own probe
finds (fzf missing, or a failed fzf probe), not reasons from a TUI call.

`fuzzy_spans(query, display)` in `fuzzy.py` replaces `fuzzy_rank`. It walks
`display` once and marks the leftmost case-insensitive subsequence of `query`,
comparing `str.casefold` per code point; adjacent marked code points merge into
one `(start, end)` run. It returns `()` when no subsequence exists. fzf `-i`
can match a row whose case fold has more code points than the original (for
example `i` matches `İx`, and `'İ'.casefold()` has two code points). Such a row
keeps its fzf rank and shows `match_spans=()`.

### Completion concurrency

Every completion call captures query, root, `Context`, and a request
generation. A new query sets the old `Context.cancel`. On the event loop, the
consumer publishes only if the generation is still current and the widget
`is_attached`. `_resolve_assist()` stays the only ASSIST writer (CC-12). Slash,
slash suggestion, skill, and path callers all call `filter_candidates` in a
worker.

### `fuzzy_rank` removal

Update these files in the same change. Delete `fuzzy_rank` when
`rg -nw 'fuzzy_rank' hermes_cli scripts tests` finds only its definition at
`fuzzy.py:32`; after the deletion, the command finds no match. The word match
skips `test_fuzzy_ranks_…` in `tests/gateway/test_complete_path_at_filter.py:144`,
which needs no change.

| File | Change |
| --- | --- |
| `hermes_cli/tui/perf.py:122-123`, `scripts/perf_report.py:148`, `:153`, `:207-263`, `:841`, `:846` | Measure `filter_candidates` on the same inputs; rename labels and docstrings to `filter_candidates`. |
| `input/_autocomplete.py:93`, `:99`, `:174` | Rename the `measure` labels to `slash_completions.filter` and `skill_completions.filter`; update the comment. |
| `widgets/overlays.py:73`, `:78` | Name `filter_candidates` in the docstring. |
| `tests/tui/test_fuzzy.py`, `test_slash_completion_regression.py`, `test_med_residual_sweep.py` | Replace direct calls with `fuzzy_spans` and `filter_candidates` assertions. Delete assertions that pin contiguous-only scoring; step 5 changes it on purpose. |
| `tests/tui/test_polish_composer.py`, `test_composer_residue.py`, `test_aud3_ic_fixes.py`, `test_aud4_ic2_fixes.py` | Patch `hermes_cli.tui.fuzzy.filter_candidates` where the test patches `fuzzy_rank`. |
| `tests/tui/test_autocomplete_perf.py`, `test_streaming_perf.py` | Replace the ranking budget with the event-loop cost of starting the worker: at most 2 ms median. |

Keep selection objects and accessibility labels.

### Behavior table

| Input or condition | Expected result |
| --- | --- |
| No binaries on `PATH` | TUI and CLI completion use the Python adapter (NT-I1); context references use `os.walk`; FUZZY_FILTER uses the degraded filter (NT-I5). |
| Every FILE_LIST backend exceeds 2.0 s or 8 MiB | Not `ok`; TUI posts one empty final batch and logs; CLI returns `[]`; context references use `os.walk`. |
| `native_tools.registry_enabled: false` | No consumer calls `Registry.call`; every original caller runs. |
| Query changes while a worker runs | Old context cancelled; late result discarded by the generation check. |
| Duplicate display labels | Selection returns the chosen candidate by request ID. |
| Empty query | Alphabetical order; `match_spans=()` on every row. |
| fzf exit 1 | Empty list; no failure reason. |
| fzf present and failing | Backend failure reason; no degraded rows, no zero-match success. |
| Malformed native output | `parse_error`; the registry tries the next backend and logs (NT-F2). |
| Filename with a newline | One path, transported NUL-delimited. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-S-AC1:** In a `git init` fixture with identical trees, compare CLI @
  completion, context-reference expansion, and `PathSearchProvider.search`
  before and after migration, with rg, with fd only, and with no binaries. The
  fixture holds fewer than 5000 files, so the CLI limit does not select a
  different subset.
  Assert equal path sets, ordering per "Consumer migration", limits, and exact
  Unicode names. Allowed differences: the TUI membership changes in
  "Decisions"; CLI results with no binaries; and names containing `\n`, which
  every consumer now returns whole, while the old CLI and context code split
  them. Evidence:
  `specs/native-tools-verification/search/`.
- **NT-S-AC2:** Through the real path, slash, and skill completion entry points,
  type a noncontiguous query, then replace it before the worker returns. Assert
  only the newest query publishes, selected IDs stay distinct, and ASSIST
  changes only through `_resolve_assist()`. Save event traces. Evidence:
  `specs/native-tools-verification/search/`.
- **NT-S-AC3:** With fzf missing, empty query, exit 1, and failing-present
  fixtures, run completion and `hermes native status` on the pinned fzf
  version. Assert each FUZZY_FILTER table row, no stale spans, and visible
  degraded or failure reasons. Evidence:
  `specs/native-tools-verification/search/`.

### Tests (13)

All tests live in `tests/native_tools/test_search.py`.

- `test_native_file_list_preserves_ignore_and_path_identity` — in a `git init`
  fixture with `.gitignore`, `.ignore`, a hidden file, and a Unicode name, rg,
  fd, and Python return equal sets for `sort="none"` and equal tuples for
  `sort="modified_desc"` with distinct mtimes, for both `hidden` values;
  completion depends on one membership rule.
- `test_python_file_list_reads_gitignore` — the Python adapter omits a
  `.gitignore`d file that the old fixed-ignore walk listed, and lists `.env`
  when `hidden=True`; TUI membership must match rg.
- `test_multiline_filename_is_not_split_into_candidates` — a name containing
  `\n` returns as one tuple element; split names insert wrong paths.
- `test_unterminated_file_list_output_is_parse_error` — rg output without a
  trailing NUL gives attempt outcome `parse_error`, not a shorter result;
  silent drops hide files.
- `test_no_binary_consumer_results` — with no binaries, `_get_project_files`
  returns the Python adapter's paths in mtime order and `_rg_files` returns
  `None`; NT-I1 requires CLI completion to keep working, and context references
  keep their `os.walk` fallback.
- `test_registry_disabled_keeps_original_callers` — with
  `native_tools.registry_enabled: false`, `Registry.call` is never called; the
  switch is the rollback path.
- `test_fzf_protocol_keeps_duplicate_candidates_distinct` — two candidates with
  equal display text return IDs 0 and 1 in fzf order, and query `pnl` matches
  `panel` and the slash command `/panel` without a prefix match; equal labels
  must not select the wrong object, and prefilters must not hide fuzzy matches.
- `test_fzf_no_match_exit_is_empty_result` — exit 1 returns `ok=True` with an
  empty tuple; a no-match is not an error.
- `test_fzf_failure_is_not_reported_as_no_matches` — fzf exit 2, and a failing
  fzf probe, each give the failure reason and no rows; NT-I5 forbids hiding a
  broken fzf.
- `test_missing_fzf_discloses_degraded_filter` — with an empty `PATH`, results
  keep input order with `match_spans=()`, and status names the degraded filter.
- `test_empty_query_clears_match_spans` — after a ranked query, an empty query
  returns `strxfrm` order with `match_spans=()` on every row; stale highlights
  mislead.
- `test_fuzzy_spans_marks_leftmost_subsequence` — `fuzzy_spans("pnl",
  "panel.py")` returns `((0, 1), (2, 3), (4, 5))`, and `fuzzy_spans("x",
  "panel")` returns `()`.
- `test_completion_worker_generation` — parametrized over path, slash, and
  skill callers: a late result never publishes, and `Registry.call` never runs
  on the loop thread (NT-I2); stale rows would replace newer input.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. Inside NT-SEARCH-2, migrate in this order:
FILE_LIST adapter, `context_references`, `commands`, `PathSearchProvider`, then
FUZZY_FILTER, its callers, and the `fuzzy_rank` removal.

## Verification evidence

No implementation or runtime check has run. The commands below are planned
checks, not recorded results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-S-AC1 | unverified | Not run | Not recorded | `scripts/run_tests.sh tests/native_tools/test_search.py` plus the criterion procedure | `specs/native-tools-verification/search/`; no runtime evidence | All checks; review, then request implementation. |
| NT-S-AC2 | unverified | Not run | Not recorded | `scripts/run_tests.sh tests/native_tools/test_search.py` plus the criterion procedure | `specs/native-tools-verification/search/`; no runtime evidence | All checks; review, then request implementation. |
| NT-S-AC3 | unverified | Not run | Not recorded | `scripts/run_tests.sh tests/native_tools/test_search.py` plus the criterion procedure | `specs/native-tools-verification/search/`; no runtime evidence | All checks; review, then request implementation. |

Record the baseline with the regression command below before the change. Run
each changed test alone between the two runs. Use `scripts/run_tests.sh`; do not
run the entire TUI directory.

```bash
scripts/run_tests.sh tests/agent/test_context_references.py tests/tui/test_path_search.py tests/tui/test_path_search_token.py tests/tui/test_path_search_unmount_cancels_walker.py tests/tui/test_fuzzy.py tests/tui/test_autocomplete_perf.py tests/tui/test_med_residual_sweep.py tests/tui/test_slash_completion_regression.py tests/tui/test_polish_composer.py tests/tui/test_composer_residue.py tests/tui/test_streaming_perf.py tests/tui/test_aud3_ic_fixes.py tests/tui/test_aud4_ic2_fixes.py tests/gateway/test_complete_path_at_filter.py
```

Coverage gap: no existing test names `_get_project_files` or `_rg_files`.
NT-S-AC1 and `test_no_binary_consumer_results` cover both.

## Rollout and recovery

`native_tools.registry_enabled` (registry spec, default `false`) is the
migration switch. Migrate one consumer at a time in the implementation order.
On stale completion, wrong path identity, or completion drift, set the switch
to `false`, which restores every original caller, and rerun that consumer's
targeted tests. No user data migration occurs.

## Upstream evidence

Candidate versions, release assets, runtime dependencies, and platform claims
need fresh upstream evidence before adoption. This draft performs no package
installation, download, benchmark, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.
