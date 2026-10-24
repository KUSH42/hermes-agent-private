# STE-T5 archive presentation evidence

**Owner:** [SEA spec](../2026-10-16-stream-effects-archive-spec.md), SEA-1 and SEA-2
**Date:** 2026-10-16
**Tested revision:** `5c3c9d788ad` plus the STE-T5 worktree change set
**Environment:** Linux 6.8.0-146-generic, hermetic `scripts/run_tests.sh`
(4 xdist workers, `TZ=UTC`, `PYTHONHASHSEED=0`), Textual `run_test` at 80×24

## Result

SEA-1-AC1 and SEA-2-AC1 pass in mounted and widget tests. SEA-1-AC2 passes
with two gaps, listed below. SEA-3 remains unverified; no terminal matrix ran.

## Change set

- `hermes_cli/tui/transcript/presentation.py` (new): `ArchivePresentation`
  owns per-source watermarks, the decoded pacing queue, the effect renderer,
  and one `Channel.CURSOR` registration.
- `hermes_cli/tui/transcript/window.py`: `set_live_tail` passes each tail
  delivery to the presentation. `_paint_tail`, the only LiveTail writer,
  paints revealed previews. `reconcile` gates each new revision before
  `_admit_view`. `_release_painted_tail_for_view` reports painted ranges.
  `close` retires the presentation.
- `hermes_cli/stream_effects.py`: `StreamEffectRenderer.drop_prefix_tui`
  removes text that a painted entry now shows, without replaying the effect.

## Watermark source (design decision)

The plan checkpoint named `services/transcript.py:next_display` as the
admission owner. The implementation does not change it. Each
`_publish_tail` snapshot already carries the SEA watermark fields:
generation and session (the marker), source ID, channel, order gap, close
state, and the projection receipt. The accepted end is the projected offset
plus the UTF-8 size of the unprojected text. The snapshot text is a hint.
For bytes below the projected offset that the controller never saw, the
presentation waits for the projection receipt, then reads
`TranscriptStore.read_source_bounded` through the controller's ledger-charged
`_read`. One read is in flight per source. The test
`test_sea_newline_entries_wait_for_reveal_without_delaying_capture` defers
the first tail delivery and proves the store-read path (`loaded` reaches 26
bytes from the store).

## SEA-1 source ranges and mounted views

Command (single process, per test):
`python -m pytest tests/tui/test_archive_stream_effects.py -q -n0`
Result: `21 passed in 33.48s`.

Observed probe for `fir`, `st\n\nsec`, `ond` with a 1 char/s typewriter and
`flash` (paraphrased from the probe output):

| Step | Entries mounted | Preview | Presentation state |
| --- | --- | --- | --- |
| After capture | none | `f▌` | loaded 13, revealed 1, durable source complete |
| After reveal | `first` (revision 1, consumed bytes 0–7) | `\nsecon▌` | revealed 12, covered 7 |
| After flush | `first`, `second` | empty | promoted, CURSOR released |

The provisional last grapheme (`d`) stays in `StreamPresentationInput`
until the next byte or flush, as SER-2 requires.

Mounted-revision checks: `assert_no_unrevealed_view` runs after every write
and every 3-token reveal. It checks every consumed and shown source range of
every mounted live-capture view. The code entry grows across revisions 1–4.
While each new line is captured but unrevealed, the mounted code view keeps
the previous lines exactly.

Mutation check: with `ArchivePresentation.eligible` forced to return
`True`, 3 tests fail (`paced-none`, `paced-flash`, and the newline test).
The original file was restored afterward.

## SEA-2

The shared intake (`LiveLineWidget._accept_units`) predates STE-T5. The
three SEA-2 tests pass for `glitch_morph` and the registry `none` effect.
Each completed line reaches the engine once. The settled effect text equals
the remaining suffix, and a split `\x1b[31m` sequence reaches the engine
intact.

## Configuration delivery (SEC scope)

`test_sea_archive_settings_style_and_pace_before_handoff[immediate-gradient]`
configures `gradient_tail` with `stream_effect_length: 7`. The archive
effect built from the controller's own `_stream_effect_cfg()` call has
`_length == 7`, and the preview carries several gradient styles.

## Bounded regression run

```bash
scripts/run_tests.sh tests/tui/test_transcript_panel_integration.py tests/tui/test_se_stream_effects_wire.py tests/tui/test_timer_pacer_lifecycle.py tests/tui/test_archive_stream_effects.py tests/tui/test_stream_effects.py tests/tui/test_thinking_widget_anim.py tests/tui/test_thinking_widget_v2.py tests/tui/test_stream_effect_rendering_contract.py tests/tui/test_invariants.py -q
```

Result: `5 failed, 601 passed in 122.48s`. Four failures are the
pre-existing `TestTWD_FpsScaling` stub failures recorded in
[rendering.md](rendering.md). The fifth,
`test_paragraph_gap_recomputes_at_page_edges_without_anchor_drift[True]`,
was new: its stub service has no `turn_id`. The fix reads `turn_id` with
`getattr`, as the controller already reads `capture_id`. The focused rerun
passes (`2 passed in 8.34s`). A third full run was not started, under the
testing rule that requires the user's approval for it.

Before wiring, the archive baseline had 127 passes. After wiring, the same
three files also passed 127/127 (69.01 s).

## Gaps and deviations

- Tables do not grow by revision in the archive grammar. The parser commits
  a table once, as one prose revision, at the table end. The test asserts
  that the table waits for reveal, not that its revisions grow.
- SEA-1-AC2: the archive has one open assistant source at a time, because
  flush closes it before a tool or a later source. The tests assert one
  registration, its release, and budget denial. Two sources that are open at
  the same time were not exercised.
- SEA-1-AC2: the abort case uses `close_turn` while reveal is partial. The
  case asserts promotion and released charges. It does not assert the
  interruption marker row.
- Scroll-away and hide promote on the next frame tick. They are not
  promoted synchronously in `scroll_changed`.
- SEA-3 (real terminal latency, CPU, and frame budget) is unmeasured.

## Recovery

Revert `presentation.py`, the `window.py` gate, and the preview wiring
together. Stored sources are unchanged. No archive rewrite is needed.
