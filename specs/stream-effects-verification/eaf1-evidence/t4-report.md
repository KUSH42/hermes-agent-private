# EAF-1-T4 report: EAF-1-AC1 live batches

Result: EAF-1-AC1 passed. In each of the four EAFB-3 batches, the first 20 counted runs have no
flip in the AC1 window, and all 16 `T` records are equal. No run in any batch, counted or
excluded, has a `follow_window` flip, so EAF-1-T1(c) (the restoring writer) is not applicable.

## Setup

- Tested tree: detached git worktree at `39830ab1002` (`dev`), no worktree changes
  (`environment.json` `worktree_changes` is empty). `T` = `250d5ece…b7aa` before and after every
  command. The live process loaded `hermes_cli/tui/transcript/window.py` from the worktree (probe stacks).
- Reason for the worktree: a first attempt in the main checkout changed `T` during its first batch,
  because another session edited `hermes_cli/file_drop.py`, `hermes_cli/tui/app.py` and
  `hermes_cli/tui/services/watchers.py`. That attempt is archived in `$V/eaf1t4-moving-tree/` and not counted.
- Harness: `39830ab1002` puts the tree root first on `PYTHONPATH`, so a worktree run imports the
  worktree code instead of the editable install. The repository root is then also on `sys.path` in these runs.
- Commands: batch B "Shared commands" and EAFB-3 Fix step 5, `--out` `$V/eaf1t4-*`. Each batch got
  the batch B rerun (`--pairs 15`, same `--out`), because 10 pairs gave 15 to 17 counted runs.
- Times: UTC 2026-10-19T00:14:07Z to 02:46:35Z. Log: `$V/eaf1t4.log`; classifier output: `$V/<batch>.classify.txt`.

## Batch results

| Batch | Runs | Errors | Crashes | Second turn started and ended | Counted | Used | AC1 flips in used | Flips in any run | Second turn end (s after `esc_t`) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `eaf1t4-esc` | 30 | 0 | 0 | 30/30 | 25 | 20 | 0 | 0 | 14.79 to 15.44 |
| `eaf1t4-noesc` | 30 | 0 | 0 | 30/30 | 22 | 20 | 0 | 0 | 21.29 to 22.0 |
| `eaf1t4-esc-160` | 30 | 0 | 0 | 30/30 | 24 | 20 | 0 | 0 | 14.89 to 15.69 |
| `eaf1t4-noesc-160` | 30 | 0 | 0 | 30/30 | 22 | 20 | 0 | 0 | 21.7 to 23.01 |

No batch has a failed attempt (`pairN/failed/`) or a direct dump. EAFB-3-AC2 (second turn in at least 90% of runs) holds in all four batches.

## Excluded runs

Every excluded run lacks the forced precondition. In 25 of the 27, the `force` record has no
`skipped` field, `started_task` true and state `anchored`, but no `queue` or `load_page` record follows
within 2 s, so no `forced: true` load exists. The cause was not investigated; it does not affect
AC1, which counts only runs with the forced precondition. In the other 2 (`eaf1t4-esc` `pair13/control`
and `eaf1t4-noesc` `pair3/control`), the forced load returned at −22.66 s and −22.17 s, before the rejoin end.

| Batch | Reason | Runs |
| --- | --- | --- |
| `eaf1t4-esc` | no forced precondition, no replay queued | 4: pair3/effect, pair8/control, pair9/control, pair15/control |
| `eaf1t4-esc` | no forced precondition | 1: pair13/control |
| `eaf1t4-noesc` | no forced precondition | 1: pair3/control |
| `eaf1t4-noesc` | no forced precondition, no replay queued | 7: pair5/effect, pair10/control, pair11/effect, pair12/control, pair13/effect, pair14/control, pair14/effect |
| `eaf1t4-esc-160` | no forced precondition, no replay queued | 6: pair1/control, pair2/control, pair2/effect, pair3/control, pair9/control, pair15/effect |
| `eaf1t4-noesc-160` | no forced precondition, no replay queued | 8: pair3/effect, pair5/control, pair5/effect, pair10/control, pair12/control, pair13/control, pair14/control, pair14/effect |

## Forced load in each counted Esc run

Times in seconds after `esc_t`. "Within 1 s" is the batch B "Disconnect" field: the `load_page_done`
falls 0 s to 1 s after the first `client disconnected` line after `stream request 2`.

### `eaf1t4-esc`: 12 of 20 within 1 s

| Run | Load entry | Load done | Disconnect | Within 1 s |
| --- | --- | --- | --- | --- |
| pair1/control | -23.16 | 1.16 | 0.18 | True |
| pair1/effect | -23.15 | 0.94 | 0.17 | True |
| pair2/control | -23.15 | 1.14 | 0.18 | True |
| pair2/effect | -23.14 | 1.41 | 0.2 | False |
| pair3/control | -23.13 | 1.14 | 0.18 | True |
| pair4/control | -23.14 | 1.26 | 0.24 | False |
| pair4/effect | -23.11 | 0.94 | 0.17 | True |
| pair5/control | -23.14 | 1.49 | 0.18 | False |
| pair5/effect | -23.14 | 1.62 | 0.12 | False |
| pair6/control | -23.15 | -14.84 | 0.19 | False |
| pair6/effect | -23.16 | -5.03 | 0.19 | False |
| pair7/control | -23.15 | 1.25 | 0.19 | False |
| pair7/effect | -23.13 | 0.94 | 0.2 | True |
| pair8/effect | -23.15 | 1.14 | 0.18 | True |
| pair9/effect | -23.13 | 1.19 | 0.18 | False |
| pair10/control | -23.37 | 0.88 | 0.16 | True |
| pair10/effect | -23.16 | 0.96 | 0.17 | True |
| pair11/control | -23.16 | 0.88 | 0.21 | True |
| pair11/effect | -23.27 | 0.87 | 0.19 | True |
| pair12/control | -23.16 | 0.97 | 0.25 | True |

### `eaf1t4-esc-160`: 0 of 20 within 1 s

| Run | Load entry | Load done | Disconnect | Within 1 s |
| --- | --- | --- | --- | --- |
| pair1/effect | -23.13 | -16.79 | 0.16 | False |
| pair3/effect | -23.16 | -17.57 | 0.19 | False |
| pair4/control | -23.13 | -17.87 | 0.23 | False |
| pair4/effect | -23.14 | 2.19 | 0.17 | False |
| pair5/control | -23.14 | 1.83 | 0.33 | False |
| pair5/effect | -23.18 | 2.24 | 0.19 | False |
| pair6/control | -23.38 | -16.42 | 0.3 | False |
| pair6/effect | -23.14 | 1.99 | 0.19 | False |
| pair7/control | -23.25 | -19.11 | 0.35 | False |
| pair7/effect | -23.11 | -18.92 | 0.18 | False |
| pair8/control | -23.06 | -18.76 | 0.2 | False |
| pair8/effect | -23.08 | -19.14 | 0.19 | False |
| pair9/effect | -23.07 | 1.58 | 0.16 | False |
| pair10/control | -23.13 | -17.22 | 0.2 | False |
| pair10/effect | -23.15 | -19.03 | 0.17 | False |
| pair11/control | -23.15 | 1.44 | 0.17 | False |
| pair11/effect | -23.32 | 2.11 | 0.2 | False |
| pair12/control | -23.16 | 16.44 | 0.34 | False |
| pair12/effect | -23.22 | -17.38 | 0.2 | False |
| pair13/control | -23.1 | -17.14 | 0.22 | False |

Observation (not an AC1 condition): at 80×24 the forced load often returns 1.0 s to 1.6 s after Esc,
near the disconnect; at 160×48 most forced loads return before Esc. In both cases no flip follows,
because Step 2 drops the replayed direction while the pane is `PINNED`.
