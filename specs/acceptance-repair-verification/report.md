# Reported acceptance gap repairs

The three reported failures and two subsequently requested failures pass.
All fourteen previous skip records now resolve to executed checks. The
repaired-file gate passes 312 tests without skips. All 42,112 collected cases
have terminal outcomes. Repository-wide acceptance remains partial: the broad
run fails, 144 changed outcomes remain unattributed, and excluded integration,
end-to-end, and unsupported Ink checks remain unverified.

## Scope and source

The source base is `8e09f8afb7a` on the existing branch. Unrelated working-tree
changes remain present. The [execution plan](../2026-10-19-acceptance-repair-plan.md)
owns scope and progress. The user directs: "Fix the reported cases; record
the backlog," then adds the two affected-file baseline failures.

Concurrent work adds documentation and evidence-script commits through
`7a20eae8266` during verification. Results record those paths. The nine repair
source and test hashes remain unchanged during the final run. Concurrent
work still limits attribution of broader test outcomes.

`hermes_cli/file_drop.py` now treats failed filesystem probes as text and
continues testing shorter path prefixes. The OpenCode test gives resolution
and validation the same fixed catalog. The web registry test includes xAI.
The gateway plugin test discovers the repository's actual plugin directory.

The two additional repairs restore implemented contracts:

- [PS-UN-2](../archive/spec-ps-unify.md): the `FilesDropped` event forwards
  remainder text through both service handlers to cursor insertion.
- [DD-PL-1](../archive/spec-dd-policy.md): folder drops require
  `display.drop_directory_as_glob` before insertion of a recursive glob.

`docs/composer-concept.md` owns the input relay boundary. Current service
configuration uses `app.cli._cfg`; the historical DD-PL-1 example refers to
`app.config`. This repair follows current runtime access and leaves the
historical spec unchanged. No concept changes occur.

## Recorded skips

The fourteen records represent the following missing coverage. Expanded
discovery increases the number of executed cases.

| Previous records | Cause | Repair | Verification |
| --- | --- | --- | --- |
| 7 | Plugin discovery searches under `tests/plugins/platforms`. | Resolve the actual repository root; assert discovery is nonempty. | 35 plugin interface cases and one discovery guard pass. |
| 1 collection skip | `mautrix` is absent. | Install the tracked `mautrix==0.21.0` pin. | Seven Matrix voice cases pass. |
| 2 | `aiohttp_socks` is absent. | Install tracked `aiohttp-socks==0.11.0` and `python-socks==2.8.1`. | Both proxy cases pass. |
| 3 | zsh and fish are absent. | Install user-local test launchers for extracted zsh `5.9-6ubuntu2` and fish `3.7.0-1`, with matching common packages. | Three real shell checks pass. |
| 1 | `qrcode` is absent. | Install tracked `qrcode==7.4.2` and `pypng==0.20220715.0`. | Real terminal QR rendering passes. |

The selected prior-skip gate passes 49 checks without skips. Python package
declarations and the lockfile remain unchanged. All five installed packages
already have exact tracked pins; installation adds no new dependency.

The user authorizes system shell installation, but `sudo` requires a password.
Tests instead use extracted binaries in user-local storage, with launchers
on `PATH`. The zsh launcher supplies extracted module and completion paths
for `-fc` commands. This installs test prerequisites without a system package
installation. The temporary test path links to that persistent package tree.

## Verification

The canonical runner uses Python 3.11.13, four workers, UTC, and its credential
isolation. Raw logs and XML remain local because they contain machine paths.
[Results](results.json) owns summarized counts and requested-case outcomes.
[Source hashes](tested-source-hashes.json) identify the tested repair files;
none changes during final verification.

| Check | Result |
| --- | --- |
| Three original cases, before repair | Three failures reproduce. |
| Default baseline | Interrupted after no progress for 130 seconds at 98%; XML records 2,921 failures, 184 errors, and 111 skipped records. |
| Focused original fixes and new path checks | Eight passes; one new assertion fails because multi-line tokenization removes quotes. The corrected four-case assertion passes. |
| Prior-skip gate | 49 passed; no skips. |
| First affected-file gate | 308 passed; the two subsequently requested baseline failures remain. |
| Additional repairs | Four focused cases pass, including both folder opt-in values and the event relay. |
| Mounted drop-echo regression | Passes after its spy accepts the new optional remainder argument. |
| Standalone confirmation | Thirteen separate single-test invocations pass; parameterized cases cover 17 checks. Shell checks use the default `PATH`. |
| Repaired-file gate | 312 passed; no failures or skips. |
| Wider file-drop tests | Four unrelated failures also occur in the baseline; remain in the backlog. |
| Ruff | All eight selected source and test files, plus the journal hook, pass. |
| Source parsing | All three changed source files parse. |
| Whitespace and skill links | `git diff --check` and `agents-links check` pass. |
| Final broad verification | Exit 1 after 1,355.94 seconds: 2,628 failed, 39,362 passed, 97 skipped, 1 xfailed, 28 errors, and 4 reruns. |
| Collection accounting | All 42,112 collected cases start and have terminal outcomes; zero missing outcomes. |
| Requested cases in the broad run | All six variants of the five requested failure records pass; all 49 prior-skip checks pass. |

The first broad verification attempt ends after 1,460 passes when the user
adds the two repair cases. Its raw evidence has the `before-two-repairs-`
prefix. It does not prove final acceptance.

The final broad run uses thread timeouts because signal timeouts did not end
the stalled baseline. The [pytest journal hook](journal.py) records collection,
case starts, and stage outcomes. The local `acceptance_journal` import points
to that tracked file. Its record supports an explicit list of unexecuted
cases even if a worker fails. Archive existing `final-collection.json` and
`final-journal.jsonl` before repeating this command; the hook requires fresh
evidence files.

```bash
PATH="/tmp/hermes-acceptance-shells/bin:$PATH" \
PYTHONPATH="$PWD/specs/acceptance-repair-verification${PYTHONPATH:+:$PYTHONPATH}" \
scripts/run_tests.sh -q -ra --tb=no --timeout-method=thread \
  --max-worker-restart=100 -p journal \
  --ignore=tests/tui_gateway \
  --ignore=tests/test_tui_gateway_server.py \
  --ignore=tests/hermes_cli/test_tui_resume_flow.py \
  --junitxml=specs/acceptance-repair-verification/final.xml
```

The runner excludes integration and end-to-end directories and tests marked
`integration`. The additional exclusions follow the project's prohibition
on testing the unsupported Ink TUI. Those exclusions remain outside coverage.
The broad run is not an assertion that every repository test passes.

## Remaining backlog

[Backlog](backlog.json) owns the exact remaining case identities and failed
stages. It records 2,653 unique failing or erroring cases, 97 skipped cases,
and one expected failure. Console totals count stage errors separately, so
their sum differs from the unique-case count.

Of the failing cases, 2,398 also fail in the baseline and 28 have baseline
errors. Another 83 lack baseline outcomes; 144 pass in the baseline and fail
in the final run. These 144 changed outcomes remain unattributed. Twelve
worker terminations and restarts, different timeout behavior, and the changed
selection limit comparison. Do not label all remaining failures pre-existing
or claim that this repair introduces no regressions.

The user defers the wider repair batch. Full collection accounting closes
the stopped-run coverage gap for this selection; failures, skips, expected
failure, and excluded checks prevent repository-wide acceptance.

## Hygiene and recovery

The canonical TUI skill records path-probe failures, current configuration
access, and the paste event relay. Memory and feedback writes are skipped:
the source, specs, plan, and Git history retain the lasting facts.

The changed source introduces no silent exception handler. Existing pass-only
handlers in `app.py` and `services/watchers.py` have inline explanations and
remain unchanged. No deployment or durable data migration occurs. A separate
authorized revert can undo the scoped source repair. Nothing is pushed.
