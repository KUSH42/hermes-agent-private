---
name: tui-development
description: >
  Textual 8.x TUI development for the hermes-agent project. Covers widget patterns,
  thread safety, testing with run_test/pilot, CSS theming, reactive state, and all
  known Textual 8.x gotchas. TRIGGER when: building, fixing, or auditing hermes TUI
  components; adding new widgets, overlays, animations, or bindings.
version: "2.0"
author: Hermes Agent
metadata:
  hermes:
    tags: [tui, textual, ui, widgets, css, testing, reactive]
    related_skills: [systematic-debugging, test-driven-development]
---

# TUI Development — Hermes Agent

---

## Ownership and reading order

Edit this repo directory. Shared agent skill paths resolve here through
`~/.agents/skills/tui-development`; do not copy between linked paths.
Read the project instructions and the concept that owns the changed surface.
Then read only the references relevant to the task.

Startup banner visuals use paint-only updates when width and height match.
`StartupBannerWidget` requests layout for the first measured frame, geometry
changes, Rich text, and content after static preload. The hidden widget has
zero width until its first visible layout; mounted tests must establish that
layout before checking repeated equal-size frames.
Startup playback retains late timer callbacks through `Timer._skip=False`.
Textual 8.2.8 `set_interval` does not expose the constructor's `skip` option;
its default skips deadlines and slows playback that consumes one frame per
callback. Keep the rate assertion and terminal completion check together.

## Reference files

Use the table to select detail without loading the full implementation history.

| File | Contents |
|---|---|
| [Architecture](references/architecture.md) | Service ownership and subsystem APIs; read when locating a change |
| [Entry point history](references/entrypoint-history.md) | Preserved inline history; search for the affected symbol or spec |
| [Output history](references/output-history.md) | Transcript history and navigation contracts |
| `references/frame-scheduling.md` | Shared frame APIs, scheduling ownership, feedback, metrics, and test details |
| `references/module-map.md` | Module ownership, class names, key APIs, test-to-module map, owner-path groups |
| `references/gotchas.md` | All Textual/hermes gotchas — non-obvious traps, test workarounds, API quirks, Textual 8.2.3 API reference |
| `references/patterns.md` | Widget rules, reactive patterns, worker patterns, keyboard conventions, lifecycle hooks, testing patterns |
| `references/changelog.md` | Implementation history — dated changelog entries for every spec/fix |
| `references/live-audit.md` | Live audit notes and open questions |
| `skin-reference.md` | Skin YAML schema, palette keys, CSS var mapping |
| `references/tmux-audit.md` | TmuxDriver usage patterns and PTY audit harness |

---


## Skin system

Full reference in [`skin-reference.md`](skin-reference.md) (same skills folder).  
Standalone skill: `hermes-skin`.

Quick facts for TUI work:
- `app.apply_skin(Path | dict)` — single entry point; triggers `refresh_css()` + invalidates hint cache, StatusBar, completions, PreviewPanel, all ToolBlock/StreamingCodeBlock.
- New `$var-name` in `hermes.tcss` must also appear in `COMPONENT_VAR_DEFAULTS` (theme_manager.py) and skin_engine.py docstring — TCSS parse happens at class-definition time.
- `SkinPickerOverlay` scans `~/.hermes/skins/` for `.json/.yaml/.yml`; `"default"` always first.
- Hot reload: `_theme_manager.start_hot_reload()` — off-thread daemon, ~2 s latency. Dict-loaded skins cannot hot-reload.

---

## Changelog

- 2026-10-24: CMR-T1 adds `PolicyReport` in the CHROME demo. Instance
  wrappers preserve production types, arguments, and results; skip the
  nested `should_animate` call inside `should_animate_widget`. Row starts
  come from subscriptions, so repeated thinking label queries update the
  gate without creating a start. Keep four samples per row with each
  handle's eligibility; V5 compares samples within one denied interval.
  CMD-T4 guards host entry points and checks removed owners before remount.
  Set `_replacing` before awaiting removal: Footer binding checks can run
  during that await. `App.action_quit` is asynchronous and must be awaited.
  A standalone StatusBar needs the production clipboard-warning selectors,
  or its child covers the bar's own render. Targeted CSS tests compare the
  copied selectors against `hermes.tcss`. See the CMD-T4 evidence report.

- 2026-10-24: CHROME demo CMD-T3 adds `chrome_widgets()` as the container
  factory and `compose_policy()` as the sidebar insertion point. The host
  sets `AUTO_FOCUS=None`; non-priority F1–F5 bindings still select scenes
  from a focused Input. `HiddenPreview` is an opaque ModalScreen with its
  own `h` binding. Input `ctrl+a` moves to the start; use `ctrl+k` after it
  to replace a value in pilot tests. Check `region.width` for total sidebar
  width; `size.width` excludes border and padding. Policy recording and
  guarded retirement remain separate CMR-T1/CMD-T4 tasks.

- 2026-10-24: Animation regression tests must follow lazy SDF baker creation
  on the first frame request. Skin loading warns on shorthand hex colors and
  preserves the raw value. STARTED thinking labels use the resolved effect;
  pass an explicit effect when checking its identity, because defaults select
  from a pool. CHROME baseline tests exposed stale assertions for these paths.

- 2026-10-24: Mounted replacement panes can precede their deferred run setup.
  The STREAM demo keeps `_run_ready` false during rebuild and enables it only
  after mounted panes initialize inputs and reservations. A regression must
  delay `restart` while allowing mount, then run an arrival frame; testing
  only unmounted panes misses the reported `NoneType.resize` crash.

- 2026-10-24: The STREAM demo drives arrivals before `AnimationClock.frame()`.
  Panes use `StreamPresentationInput` and `StreamPresentation`; one CURSOR
  admission covers every pane and stays valid against its own budget entry.
  Keep accepted raw prefixes in required capacity separate from optional
  decoders. A failed `feed()` can consume units before raising, so reconstruct
  from that prefix through a fresh production input, including `finish()`.
  See the frame reference and `specs/stream-demo-verification/SUMMARY.md`.

- 2026-10-24: Shimmer anchors elapsed travel at source mutations, not each
  frame. Sample against the preceding source length before append, prefix
  removal, or phase-preserving clear. Fixed anchors prevent frame-schedule
  rounding from choosing opposite sides of a wrap. Its reset phase starts at
  the left margin, so the first paint can have no effect spans; test later
  movement and retained demand instead of requiring initial decoration.

- 2026-10-24: `StreamPresentation` owns the pending cluster queue, atomic
  pacer delivery, effect registration before host paint, and cursor decoration.
  Hosts supply resolved settings and `before_reveal`, `on_reveal`, and
  `on_failure`; the gate runs for immediate and paced delivery. The first
  callback failure logs, closes, and invokes fallback once. Archive adapters
  retain visible units, byte watermarks, reservations, and the CURSOR group.
  Build render input from those units and retire decoded Python characters.
  `begin_finish_tui(now)` fades GradientTail through normalized `settle_frames`;
  prefix retirement preserves ramp weights and the original finish deadline.
  Both clear forms reset completion. Other effects keep their finish behavior.
  Compare resolved Rich styles when canonical span segmentation differs.
- 2026-10-24: Bounded serial test loops under `systemd-run` need an explicit
  working directory and `--expand-environment=no`; otherwise systemd expands
  shell loop variables before bash receives them. Verify `cpu.max`,
  `memory.max`, and `memory.swap.max` before the test run.
- 2026-10-24: `TranscriptService.project` groups one-slice stage, segment,
  and publish records when the complete writer operation fits. The existing
  slicer owns size/row boundaries; multi-slice or oversized envelopes keep
  separate operations. Preserve queue-capacity and receipt checks.
- 2026-10-24: Frame probes must observe `TranscriptStore.read_segments` on
  source-session facades. An owned `LogicalAnchor` has an implicit session.
  `ReasoningRegion` owns sibling entry bodies and the shared controls; the
  root body does not own its child bodies. See output history.
- 2026-10-24: Retire covered code previews inside the geometry transaction
  that exposes an archive view. Group reveal and replacement can paint before
  their caller resumes. See the publication regression and output history.

- 2026-10-24: An accepted Textual display payload can retain preceding scroll
  geometry after `scroll_y` changes. Observe actual driver writes before
  recomputing compositor strips. `Compositor.full_map` can trigger layout;
  diagnostic snapshots use cached maps and record their invalidation state.
  `FrameRecorder` records unavailable off-screen debug regions as `None`;
  its mounted regression forbids arrangement during that observation.
  See `display_payload.py` and its bounded control in the session integration
  verification directory.

- 2026-10-24: `FrameRecorder.display` excludes null payloads and active
  batches before recording a frame, while delegating every call to Textual.
  `ArchiveWriter._submit_waiters` preserves capacity notifications for blocked
  producers while quiet partial commits avoid waking drainers. See
  [output history](references/output-history.md#changelog).

- 2026-10-24: `observe_writer_targeted(..., attach_on_drain=True)` captures
  the first selected drain within its existing deadline. Stop a writer after
  failed attachment only after releasing its condition and restoring patches.
  See [output history](references/output-history.md#timestamped-writer-trace-alignment).

- 2026-10-24: Native verification must retain actual child exit in every
  observer mode. Timestamped constructor tracing can exhaust its cap before
  the setup drain. See [output history](references/output-history.md#timestamped-writer-trace-alignment).

- 2026-10-24: `writer_timing.py` maps timestamped diagnostic traces through
  bracketed clock anchors. Keep CPU nesting, clock-step rejection, detach
  tails, and exception propagation covered. See [output history](references/output-history.md#timestamped-writer-trace-alignment).

- 2026-10-24: Capped writer stack counts do not measure drain blocking.
  Reuse the existing stack and syscall-duration parsers; verify interval
  coverage before attributing delay. See [output history](references/output-history.md#isolated-writer-blocking-traces).

- 2026-10-24: Fallback checks must observe parser entry, saved segment markers,
  and displayed notices separately. Reveal virtualized bodies before checking
  their paint. See [output history](references/output-history.md#explicit-fallback-observation).

- 2026-10-24: Real-provider startup checks must use an isolated profile and
  preserve production credential, agent, and stream paths. Keep slow inference
  bounds separate from startup and exit deadlines. See
  [local-provider evidence](references/output-history.md#changelog).

- 2026-10-23: Verify dependencies in a new snapshot-local virtual environment
  with isolated imports. Keep configured and configuration-neutral install
  results separate. See
  [installation evidence](references/output-history.md#changelog).

- 2026-10-23: Target one writer with exact-tracer permission and verified
  `TracerPid`. Queue drain precedes receipt Future completion; explicit
  detach can leave an unterminated trace. See
  [writer observation](references/output-history.md#isolated-writer-blocking-traces).

- 2026-10-23: Capped strace exits before detached children unless `-D`
  preserves child ownership. Verify actual status and truncated stacks. See
  [bounded stacks](references/output-history.md#isolated-writer-blocking-traces).

- 2026-10-23: Write isolated diagnostic results on failure as well as success.
  Preserve partial checks and child status before propagating errors. See
  [blocking traces](references/output-history.md#isolated-writer-blocking-traces).

- 2026-10-23: Isolate writer syscall latency with frozen workloads and native
  thread IDs. Keep lifetime traces separate from drain samples; full C stack
  tracing can fail cleanup. See
  [blocking attribution](references/output-history.md#isolated-writer-blocking-traces).

- 2026-10-23: A failed native drain can have little completed runqueue
  wait and many timeslices. Preserve that result without assigning a
  blocking cause. See
  [scheduler observation](references/output-history.md#writer-scheduler-boundary-observation).

- 2026-10-23: Read task runtime and completed runqueue wait at existing
  drain boundaries. Verify delivery with separate same-CPU processes;
  do not infer storage time from a remainder. See
  [scheduler observation](references/output-history.md#writer-scheduler-boundary-observation).

- 2026-10-23: Native writer CPU observation can retain a failed setup drain
  and successful cleanup. Child exit 0 and summary delivery do not prove
  native acceptance. See [CPU observation](references/output-history.md#writer-cpu-boundary-observation).

- 2026-10-23: Observe writer CPU at drain boundaries without phase hooks.
  Linux task counters are quantized; retain sampling envelopes and missing
  counters explicitly. See [CPU observation](references/output-history.md#writer-cpu-boundary-observation).

- 2026-10-23: Isolate writer storage costs by freezing production-generated
  operations and replaying identical records with real receipts. Separate
  profile elapsed time from worker-lifetime CPU. See
  [isolated attribution](references/output-history.md#isolated-writer-replay).

- 2026-10-23: A native drain summary survives unforced child exit 0.
  A successful drain can consume 4.885 s of its five-second budget; retain
  overlapping phase costs without assigning historical causation. See
  [observed drain costs](references/output-history.md#successful-drain-summaries).

- 2026-10-23: Opt-in writer-cost summaries retain two drain returns and
  final counters even after success. Allow diagnostic child cleanup before
  requiring exit code 0 and the summary. See
  [drain summaries](references/output-history.md#successful-drain-summaries).

- 2026-10-22: A passing native writer-cost observation emits no failure
  artifact and supplies no cumulative cost evidence. See the
  [observed result](../../specs/session-presentation-verification/integration/SUMMARY.md#approved-native-cost-observation-2026-10-22).

- 2026-10-22: Cumulative writer diagnostics must retain active phase time
  at drain entry and return. Nested phase costs overlap; completed maxima
  cover the observer lifetime. See
  [writer costs](references/output-history.md#cumulative-writer-cost-observation)
  for the opt-in hook, controlled checks, overhead, and stopping rule.

- 2026-10-22: The approved native writer observation captures the failed
  deadline during SQLite commit. See
  [writer observation](references/output-history.md#failure-only-writer-observation)
  for the limits of a single stack sample and the evidence link.

- 2026-10-22: Failure-only archive-drain observation must retain state at
  the failed return, preserve deadlines, and omit source content. See
  [writer observation](references/output-history.md#failure-only-writer-observation)
  for the wrapper, controlled checks, and native-run restriction.

- 2026-10-22: Keep HermesApp resize debounce separate from Textual's screen
  timer. A pending framework timer plus app debounce reproduces cancelled
  screen delivery; the negative control passes. See the resize ownership
  notes in [module map](references/module-map.md) and the
  [integration evidence](../../specs/session-presentation-verification/integration/SUMMARY.md#resize-delivery-repair-2026-10-22).

- 2026-10-22: After `TranscriptService.close_turn`, the serialized CLI reader
  still has the old turn ID. Before slash-command output, drain the accepted
  prefix with the existing policy deadline, then call `StreamIngress.bind_turn`.
  Preserve stale validation for late provider readers. Native startup probes
  use `--commands` to verify `/status` and `/quit` after a completed turn.
  Disable unrelated fixture downloads with `TIRITH_ENABLED=false`.

- 2026-10-21: Interactive Textual dispatch defers MCP discovery through
  `HermesCLI._tool_readiness` (`hermes_cli/tool_readiness.py`). Its condition
  releases chat only after the shared daemon job settles; retirement releases
  chat and reload waits without joining discovery. Pending user echoes must
  wait too: `echo_user_message` persists archive input, and its deferred echo
  needs `TranscriptService.wait_ui()` before stream readers bind. Final MCP
  teardown tracks unregistered tasks and refuses admission under the same
  lock. See [startup readiness](references/entrypoint-history.md#startup-readiness-and-pending-mcp-exit).

- 2026-10-21: Reasoning replacements must apply the existing
  `TranscriptWindowController._order_children(region)` before publication.
  That helper also assigns paragraph gaps. Waiting until the final pass
  lets identical staged bodies lose 19 rows, clamp the reader's scroll,
  and publish displaced source before final restoration. Observe actual
  compositor frames and compare source rows at both terminal sizes.

- 2026-10-21: Mounted reasoning-publication regressions can mark pending
  repaint after hidden staging and after reconciliation returns. Observe
  actual compositor calls before commit and before the next paint slice;
  timer attempts do not prove either boundary. Schedule request, pin, or
  cancellation changes with `call_soon` to exercise the checkpoint yield.
  Keep old reservations charged and require staged reservations to release.
  The two-call checkpoint candidate fails reading rows: intermediate extent
  shrinkage clamps scroll before final reconciliation restores the row.
  Independent source-only probes fail on inherited runtime too. Keep this
  candidate unapplied; see the range publication diagnostics and report.

- 2026-10-21: Textual queues compositor callbacks from layout inside a
  batch; callback dispatch reads the current map without a batch guard.
  Releasing a batch does not service paint before a caller opens another
  slice. Assess checkpoints around reasoning publication, preserving the
  full-layout, compensation, and scroll-layout transaction. The offline
  publication checker exercises installed Textual methods and existing
  controller guards; it does not prove mounted geometry or latency.

- 2026-10-21: Screen-timer diagnostics must distinguish a pending sleep
  future from a completed future awaiting task resumption. Sample timer
  identity, active state, `_run` locals, and the actual sleep handle deadline;
  a due deadline alone does not prove readiness. Layout caller selection
  must pass the `_HermesScreen._refresh_layout` forwarding method. Preserve
  the Textual dispatch method for queued compositor calls. Offline checks
  use the installed timer with a controlled future and synthetic call stacks.

- 2026-10-21: Relate paint gaps to callback boundaries, not layout durations
  alone. Two layouts in one callback cannot admit a timer between them;
  a brief batch release does not yield. A prior deadline plus its interval
  gives a nominal deadline, not observed timer readiness. Clip callback
  work at benchmark compositor-entry timestamps and count nested work once.
  See the range `boundary_analyze.py` and output-history notes.

- 2026-10-21: Callback diagnostics can keep fixed scalar slots in untracked
  bytearrays, then expand dictionaries after measurement and observer teardown.
  Bound string tables as well as rows; reject row or label overflow before
  accepting coverage. Keep coroutine leaf, line, and depth instead of retained
  frame chains. Scalar storage limits retention, but callback execution still
  changes timing. See the range probe's `scalar_trace.py` and offline check.

- 2026-10-21: Callback/deadline tracing must bound retained objects before
  using collection times for causal claims. Full per-callback dictionaries
  create a large observer heap. When wrapping `asyncio.Handle._run`, save
  the app during an active Textual context; use that saved app for batch
  state outside the callback context. Record pause/resume state with timer
  deadlines; an old deadline alone does not prove event-loop blocking.

- 2026-10-21: For paint-gap attribution, observe the benchmark's installed
  compositor callback and read its gap values rather than starting a second
  paint clock. Check max, p99, and dropped-frame aggregates for equality.
  Exclude worker-thread collections and use clipped synchronous-span unions;
  asynchronous pass duration includes waits and cannot prove a loop block.

- 2026-10-21: The TG-AC3 scroll-baseline probe requires `SPR_SCROLL_OUT`.
  Set a fresh observation directory in its launcher before starting pytest.
  A baseline snapshot must verify imported runtime paths as well as hashes;
  linked test fixtures can otherwise conceal imports from the candidate.
  Record benchmark p95 results and TG-AC4's paired gap result separately.

- 2026-10-21: Reconcile-end capacity-notice clearing must use
  `TranscriptWindowController._geometry_update(panel)`. Full layout can
  clamp scroll after computing the body map; the transaction follows or
  restores the anchor, then refreshes visible geometry before paint. The
  independent source-row check detects the three-row stale-map failure.

- 2026-10-21: Report original scenario assertions separately from an
  independent post-scenario source-row check. A mounted notice-removal
  case can pass its source-byte and eligible-row checks while the independent
  check finds delayed rows. See the capacity-removal output-history notes.

- 2026-10-21: A notice-removal source-row check can freeze a pre-removal
  painted marker, then derive rows from retained source order and scroll
  displacement. Parse source markers separately from trailing scrollbar
  glyphs. Run artifact checks after the mounted scenario to preserve its
  observation schedule; see the capacity-removal output-history notes.

- 2026-10-21: Capacity-notice removal can clamp scroll after full reflow,
  leaving the first paint on the previous body map. A per-paint eligibility
  check can pass when that check uses the same stale geometry. Observe raw
  compositor maps and compare an independent expected source row. See the
  capacity-removal notes in [output history](references/output-history.md).

- 2026-10-21: `geometry/run.py` asserts one CPU and 2 GiB; `range/pty_probe.py`
  and the gap benchmark assert two CPUs and 6 GiB. A wrong cgroup fails the
  guard before any case runs. Under these limits, fixture setup can miss the
  five-second `writer.drain` deadline in `settle` or the PTY probe; the
  failure precedes behavior checks. Rerun only that test, at most twice.

- 2026-10-21: A full pass can start pinned and receive a user unpin while a
  store read waits. Before applying pending estimates, capture the displayed
  anchor and current user-row counter if the pass has no anchor. Keep
  unpublished revision-0 entries outside hint keys and stored slot inputs;
  their missing-value estimate stays at the sampled average until publish.
  Passing test counts can hide logged preparation errors; inspect owner logs.

- 2026-10-21: `_reconcile_slot_inputs` corrects spacers through existing
  restoration without reading or advancing a descriptor page. `_slot_only`
  coalesces those passes; a normal request takes priority. Schedule from the
  affected slot, not its whole block. `GeometryTable.latest_input` compares
  the latest value per slot or root so a rapid reversal can supersede an
  older queued value. Cancellation fixtures must isolate their caller and
  settle optional reads and writes before whole-ledger snapshots.
  Cold eviction can leave retiring views attached while a worker returns.
  `_slot_published_serial` must match the replacement table before its
  preparation starts; `views` being nonempty does not prove publication.
  Bind that publication to the pass's table and geometry epoch. Start
  preparation from `_slot_after_reconcile`, after the foreground task ends.
  `RangeSpacer.set_range` skips unchanged `Static.update` calls, because
  Textual 8.2.8 requests layout even when content stays equal.
  Benchmark shutdown awaits all owned workers after measurement before
  asserting a zero ledger.

- 2026-10-20: Range geometry uses `GeometryTable`, `GeometryBlock`, and
  `GeometrySlot` in `transcript/geometry.py`. `slot_table` holds applied
  values; `_slot_current` invalidates late work before a pass-end swap.
  Preparation reads descriptors, hints, and shared `ReasoningRegions.valid_root`
  metadata only. `height_reservations` owns input and block charges; read
  charges remain with their worker. Watch the real scrollbar's `grabbed`
  reactive to defer inputs until release. Detached table tests must supply
  `_vertical_scrollbar`, because its lazy property starts a Textual widget.
  Resize tests wait for the delivered resize paint before checking profiles.
  See the [range contract](../../specs/2026-10-20-transcript-geometry-range-spec.md).

- 2026-10-20: Unchanged-page probes must separate automatic page refill from
  source drift. Record selected page IDs, spacer totals, scroll offset,
  virtual height, and the source anchor before each pass. Idle
  `OutputPanel.action_pause_scroll()` does nothing; use `_scroll_by_user`
  to establish reading intent in a mounted probe. A programmatic
  `scroll_to()` can leave the panel pinned and the next pass follows the
  live edge. The range pre-code probe compares two hosts at both sizes;
  only passes with equal selected pages qualify as unchanged-page evidence.
  The shared `tests/tui/test_transcript_window.py::setup_window` fixture must
  bind the real `TranscriptService.pinned` method with `service.app` set;
  reasoning-region retirement calls that method during benchmark seeks.
  See [range baseline](../../specs/session-presentation-verification/geometry/scroll-baseline/SUMMARY.md).

- 2026-10-20: Persisted geometry uses `transcript/geometry.py` for profile
  hashes and source-qualified hint keys. Measure after pass-end
  `restore_anchor`, with matching selected revision, source, and profile.
  `TranscriptWindowController` keeps bounded known values and queued writes
  in `height_reservations` with `metadata=0`; dequeued charges stay with the
  worker until its transaction returns. See the persisted-hints notes in
  [output history](references/output-history.md#persisted-entry-geometry-hints).

- 2026-10-20: `TranscriptWindowController.entry_key` qualifies inherited
  reasoning views with their source session. Region publication, retirement,
  selected-page replacement, and seeks must preserve that identity.
  `LogicalAnchor.source_session_id` distinguishes equal inherited and owned
  entry IDs. Override admission and rollback also require a source-qualified
  lookup: an unqualified lookup returns no result when IDs are ambiguous.
  Preserve `code_can_toggle` eligibility for code-first reasoning roots.
  Their code toggle uses the region's root choice and moves focus to the
  surviving region control when the body disappears.
  Focused reveal resolves the resident key and focuses the surviving copy
  control for a collapsed region. Body spacers carry the resident key;
  `load_segment_page` resolves its raw entry and selected source descriptor.
  A later region pass retains the loaded cursor before consulting an older
  reading anchor, so a completed body-page request does not reset.
  A backward `read_segments` call returns descending segment sequences. A
  one-record test page starts at the tail; its spacer requests earlier rows.

- 2026-10-20: The session-rendering implementation adds controller-owned
  reasoning runs and `ReasoningSourceTarget` snapshots. Selected revision ranges
  own source identity; the recovery cursor moves to parser children. Repeated
  copy cancellation must keep worker charges until the thread finishes.
  `Reservation` is a dataclass, and `release()` changes its equality; remove
  charges by identity, never with `list.remove`. Views mounted in the current
  pass have no layout height, so `ReasoningRegions.rows` and `budget_dropped`
  start the window's row budget. A region can detach when a later read in the
  same pass removes its shell; the window then schedules another pass.
  Synthetic acceptance passes. See the [implementation handover](../../specs/2026-10-20-session-rendering-implementation-handover.md).

- 2026-10-20: Resume fixtures must include reasoning roots outside the loaded
  descriptor page. A complete parent chain in storage does not prove mounted
  region ownership. Check unchanged reconciliation for both source position
  and scroll extent; settled content checks can miss a scroll jump. The
  drafting pass authorizes no implementation. Each child owns its later
  approval and implementation state.

- 2026-10-20: Resume binding awaits the history reader before reading archive
  extent off the UI thread. An eager extent read can raise `ArchivePreparing`
  before reader activation and leave both output and input blocked. Rebuild a
  seeded archive index to test this state; appends keep a new index ready.
  See [output history](references/output-history.md#query-scaling).

- 2026-10-20: `_HermesScreen._update_timer` disables Textual's skipped
  deadlines on the existing screen timer. A late callback otherwise advances
  its next sleep by two update periods while dirty messages wait. Screen still
  pauses after each callback, so a clean screen does not replay overdue ticks.
  History benchmark hosts must use `_HermesScreen` to measure this setting.
  See the timer notes in [frame scheduling](references/frame-scheduling.md).

- 2026-10-20: Delay-flow frame checks report the first bad frame and the bad
  frame count. The report includes painted rows, eligible source ranges,
  follow state, scroll geometry, and event sequence. Preserve the original
  failure when later isolated and file-order checks pass; those passes do
  not identify its cause.

- 2026-10-20: Transcript paint checkpoints service pending dirties after
  compensated boundaries without treating timer attempts as receipts.
  `capture_anchor(store=False)` captures the displayed source in both reading
  and pinned panes without replacing the requested destination. Storing callers
  preserve the pinned early return. Mounted cold-seek tests hold preparation
  and cleanup separately, force geometry above the retained source, and check
  every paint. Read settled raw source to assert exact producer-byte equality.
  A timer-paint wait can still exceed the accepted gap when all batches fit;
  trace batch ownership and callback handoffs before attributing a gap to layout.
  Seek cancellation invalidates its guard before
  shielded cleanup can resume. See the checkpoint notes in
  [output history](references/output-history.md#paint-checkpoints-and-requested-seeks).

- 2026-10-20: A bound on each Textual batch does not bound paint gaps.
  THQ-D16 records 1,714 batches below 33 ms but a 67.709 ms paint gap:
  short hidden-view slices, final group reveal, and final anchor layout
  accumulate before a compositor call. Trace outer batch spans and
  `Screen._refresh_layout` alongside callbacks; nested layouts overlap
  batches and must not be added twice. `_end_paint_slice` checks its forced
  paint after work only for `group=True`; the final reveal uses `False`.
  See the [diagnosis](../../specs/transcript-query-scaling-verification/thq-d16-20261020/SUMMARY.md).

- 2026-10-20: The THQ-D4 harness-only log retry passes when the harness runs
  inside the repository and copies the unfiltered log before teardown.
  Tmux can move its pane child into a separate systemd scope; verify the
  child's resource ceilings before claiming the runner covers it. A resized
  paint can precede reconcile completion, so matching terminal dimensions
  alone do not establish the required anchor-restoration trace. The parent
  probe now waits for the post-delivery reconcile within the same five-second
  budget; all four terminal settings pass with every assertion retained. See the
  [tmux audit changelog](references/tmux-audit.md#changelog) for evidence.

- 2026-10-20: Resource-check PID selection for `systemd-run` is recorded in
  the [tmux audit changelog](references/tmux-audit.md#changelog), with the
  THQ-D4 preflight evidence.
- 2026-10-20: THQ-D14 combines the final transcript range, order, focus,
  and anchor changes in one layout. `restore_anchor(follow=...)` owns the
  immediate pinned follow. Its measured layout can request another layout
  through `virtual_size`; serve descendant requests and the panel's own
  request before the existing settle callback. `walk_children` excludes
  the root. See `references/output-history.md` for the regression method
  and `specs/transcript-query-scaling-verification/thq-d14-20261020/SUMMARY.md`
  for evidence. This entry describes the implementation, not acceptance.
- 2026-10-20: A thread that samples the event-loop thread with
  `sys._current_frames()` gets the GIL at once while the loop waits in
  `select`, but only at the 5 ms switch interval while Python code runs.
  Unweighted sample counts overstate idle time 5 to 10 times; weight each
  sample by the time since the previous one. Wrap the frame walk in
  `try/except AttributeError`: a frame chain read from another thread can
  hold a non-frame object and kill the sampler. `call_after_refresh`
  callbacks run only after the next timer-driven `Screen._refresh_layout`,
  so `refresh(layout=True)` plus a wait costs one full layout and paint
  (49 ms median, 170 ms worst on a 160×48 history screen). Evidence:
  `specs/transcript-query-scaling-verification/thq-d10-20261020/SUMMARY.md`.
- 2026-10-19: Textual 8.2.8 layout gotchas (THQ-D9). `Screen._refresh_layout()` clears `_layout_widgets` but not `_layout_required`, and `Layout` messages queued before an explicit layout set the flag again, so the update timer repeats the full reflow; `TranscriptWindowController._settle_layout_requests` drops them with a `screen.call_later` callback (screen messages run in order). A `display=False` widget's layout request still forces a full screen reflow. A non-scroll `_refresh_layout` also paints the whole screen. `SpatialMap` (100×20 grid) appends a tall widget to every grid square it covers, and `StylesCache.set_dirty` adds every row number of a refreshed region to a set.
- 2026-10-19: Textual paints only from the screen update timer
  (`Screen._on_timer_update`, `MAX_FPS` 60), and only when
  `app._batch_count` is 0 at that moment. Releasing the batch for one
  `asyncio.sleep(0)` between work slices almost never lets a frame paint;
  animations starve for the whole pass. History reconcile now keeps new
  views hidden and reveals them in `reveal_group_ms` groups (THQ-D6). To
  measure frame gaps in a test, refresh a small widget at
  `FRAME_POLICY.hz` and wrap `screen._compositor_refresh` to record paint
  times (`tests/tui/test_transcript_resources.py`). Patch a module's `time`
  name with a `SimpleNamespace`, not `time.monotonic` itself: asyncio
  reads the global clock.
- 2026-10-19: `rich.syntax.Syntax` given a language name calls
  `pygments.get_lexer_by_name` on every render; a per-row history view paid
  29,083 lookups (14.8 s profiled) in one cold run. Pass a cached lexer
  object instead: `transcript/replay.py` `history_lexer(name)` caches
  `Syntax("", name).lexer`, so Rich keeps owning the lexer options. It
  returns `None` for an unknown name; pass the name then (THQ-D5).
- 2026-10-19: Textual layout costs found by profiling cold history paging
  (`specs/transcript-query-scaling-verification/thq-d4-profile-20261019/`).
  `App._begin_batch` is app-wide: while the count is above zero,
  `screen.py` skips every update, animations included. Reading
  `Widget.region`/`size` on a widget outside the visible map after a reflow
  rebuilds `Compositor.full_map` over all mounted widgets; `refresh()` with no
  regions reads `size` through `_set_dirty`, so each refresh after a layout can
  pay that rebuild. `Static.update()` defaults to `layout=True`. Rich
  `Syntax(text, "name")` calls `pygments.get_lexer_by_name` on every
  highlight; pass a lexer object built with Rich's options (`stripnl=False`,
  `ensurenl=True`, `tabsize`) to avoid it without changing output. `cProfile` overhead on the
  resource benchmark is about 25%.

- 2026-10-19: `TranscriptWindowController.reconcile` holds one Textual batch
  per `reconcile_slice_ms` slice (`_begin_paint_slice`/`_end_paint_slice`).
  While `_paint_slice` is set, `_geometry_update` records its widgets and the
  per-view `hold` sets `_paint_slice_hold`; the slice end compensates once.
  New code that needs fresh geometry inside the descriptor loop must not
  expect a layout after each view. A layout probe must count timer layouts
  too: `_on_timer_update` calls `_refresh_layout`. Evidence:
  `specs/transcript-query-scaling-verification/paint-batch-20261019/SUMMARY.md`.
- 2026-10-19: Textual 8.2.8: an explicit `screen._refresh_layout()` inside
  `app.batch_update()` queues `_compositor_refresh` through `call_later`,
  and it does not clear `screen._layout_required`. One explicit layout per
  mounted view therefore costs two full layouts and two full renders. Under
  a held batch, `call_after_refresh` callbacks still run on idle, but a
  `restore_anchor` inside the batch reads stale geometry. Benchmark apps that
  subclass plain `App` regenerate the design on every
  `get_css_variables()`; `HermesApp` memoizes it. Evidence:
  `specs/transcript-query-scaling-verification/cold-diagnosis-20261019/SUMMARY.md`.
- 2026-10-19: AOD-4 removes the obsolete `LiveOutput` reservation route
  from the output-history reference. The archive owns admitted source;
  `StreamIngress` retains local terminal backpressure.

- 2026-10-19: Load evidence-only pytest plugins through `PYTEST_PLUGINS`
  when tests import `hermes_cli.main`. Its import-time profile parser
  consumes `-p <valid-profile-name>` from `sys.argv`; pytest's
  `-p aod_watchdog` becomes a nonexistent profile and raises `SystemExit`.
  Environment loading preserves the 45-second protocol watchdog and the
  runner's 30-second test timeout. File 73 passes after this invocation
  correction; preserve its original failed evidence separately.

- 2026-10-19: `TranscriptService.finish_close` handles parser-drain
  `CapacityError` as interrupted projection, then finishes the writer within
  the existing deadline. Raw admitted source and recovery ranges remain.
  Keep this exception separate from `_writer_failed`: resident metadata
  pressure is not a storage failure. A deterministic regression first commits
  a prose prefix, keeps another tail pending, then reserves all remaining
  ledger bytes. A lone tail reuses the initial entry and does not force the
  failing metadata reservation. Assert writer termination and release of
  workspace/cache reservations after `finish_close`.

- 2026-10-19: `MessagePanel._bootstrap_type_gap` tracks the spacer before
  its empty response block. Consecutive same-type non-prose blocks mount
  before that spacer; different types keep their gap. Preserve each
  block's `_history_mount_ack` when choosing the insertion anchor. An
  archived placeholder can have no layout width, so `response_log.write`
  need not populate `_plain_lines`. Mounted branch tests must establish
  prose through `write_with_source(Text(...), plain)` and assert
  `_has_any_prose_content()` before mounting blocks. Cover both empty and
  populated prose, because the empty branch formerly put a spacer between
  consecutive same-type blocks. Real tool-block CSS rhythm remains owned
  by `docs/concept.md` “Multi-block rhythm”.

- 2026-10-19: `widgets.renderers` resolves the prose compatibility exports
  `InlineProseLog` and `MathBlockWidget` through module `__getattr__`
  (PEP 562) and caches the resolved classes. Eager re-exporting imports
  `prose` while its `CopyableRichLog` base is still loading. Test both
  module orders in fresh subprocesses; in-process imports can hide the
  cycle through `sys.modules`. `tests/tui/test_prose_imports.py` checks
  identity with the owning classes and missing-name behavior. The original
  file-16 collection error now has 18 passing tests; see
  `specs/aod-verification/continuation-20261019/`.

- 2026-10-19: Fresh-process AOD verification exposes a collection-time circular
  import when `test_aud4_st_fixes.py` imports `widgets.prose` before
  `widgets.renderers`. The test and both modules match HEAD. Combined
  collection passed this import boundary; isolated collection fails. Preserve
  the collection error and missing nodes instead of claiming acceptance.
  See `specs/aod-verification/serial-20261019/SUMMARY.md`.

- 2026-10-19: AOD mock-harness verification finds that the repository's
  `tests/conftest.py::_timeout_handler` raises ordinary `TimeoutError`.
  `IOService.consume_output` catches `Exception`; a mock transcript can
  make recovery spin without yielding and catch that timeout. Use explicit
  `_svc_transcript = None` in non-archive mock tests. Queue fallback tests
  also require `_stream_ingress = None`. Keep per-node journals and an
  external protocol watchdog when checking these harnesses. Preserve the
  normal test timeout. Check isolated setup failures before changing
  production code. See the AOD renewal summary and the testing note in
  `references/gotchas.md`; corrected-tree acceptance remains open.

- 2026-10-19: Archive overscan can evict explicitly requested warm bodies
  under FIFO cache eviction. Caller timing separates this recurring seek
  failure from total layout cost: preserving the two benchmark targets passes
  the active-bash warm gate without removing geometry measurement. The
  controller ranks cached bodies by their successful explicit navigation ID;
  `_pop_cached_view` evicts unrequested overscan, then the oldest requested
  body, at both capacity-eviction sites. Keep capacity and reservations bounded.
  Test warm-target identity and absence of body rereads after page refills.

- 2026-10-19: Large archive spacers add Textual spatial-map insertion and
  style-cache dirty-row costs even when their content is blank. Test-process
  probes can isolate these costs. Bucket tuning, alone or combined with
  bypassed spacer dirty rows, still fails the active-bash latency gate. Retain
  raw movement samples and source hashes; periodic slow movements need timing
  before a production fix. See the THQ continuation evidence.

- 2026-10-19: Shared file-drop resolution uses `_path_exists` for candidate
  probes. `Path.exists()` can raise `OSError` for long pasted commands or
  comments after a valid path. Treat failed probes as text and keep testing
  shorter prefixes. Multi-line parsing removes path quotes before returning
  unresolved tokens; single-line parsing retains the original rejected text.
  `HermesApp.on_hermes_input_files_dropped` must forward `remainder_text`
  through both drop handlers to `_insert_plain_text`; testing the message
  payload alone misses a broken relay. DD-PL-1 folder glob opt-in reads
  `app.cli._cfg["display"]["drop_directory_as_glob"]`, matching current
  service configuration access, rather than the historical `app.config`.
  Drop-handler fixtures need `app.io.get_working_directory()` and the four
  prompt-state fields. Use the real classifier for folder opt-in tests;
  mocking `directory_glob` bypasses the configuration check.

- 2026-10-19: Bare `HermesCLI.__new__` banner fixtures need
  `_prelaunch_artefacts_pending`, `_first_input_seen`, and disabled startup
  effects in `config` before calling `show_banner`. Give display tests explicit
  branding and tool glyphs so active skin state cannot change assertions.
  `_build_status_bar_text` reads compression count before its width branches;
  wide rows otherwise lose background status through the exception fallback.

- 2026-10-18: THQ moves current archive navigation to SessionDB's derived
  selected-order index. Read tokens cover page, batched mounting boundaries,
  and extents. See [output history](references/output-history.md#query-scaling).

- 2026-10-18: TVR tracing uses `FrameRecorder.expect_resize` and
  `resize_painted`: an effects paint can arrive before pane resize delivery.
  Require the requested app size and matching delivered pane size before
  accepting the receipt. `_refresh_layout` can publish a paint before the
  pane's resize handler; classify that transient lag separately from a
  completed geometry batch. Terminal capture needs the same receipt after
  restoring the original size and an actual tmux cell assertion. A fixed
  0.3-second parent wait captured a cropped old screen despite later correct
  compositor frames. `visual_acceptance_report.py` validates source retention,
  anchored rows, completed pinned geometry, terminal cells, and source hashes;
  it retains every pinned lag interval and rejects incomplete current evidence.

- 2026-10-18: Explicit archive return-to-live uses the controller navigation
  owner and reloads same-revision historical body pages. Pinned geometry reads
  follow generation only for pinned panels; anchored WindowPanel fixtures do
  not implement pinned follow. Code collapse/expansion measures the entry and
  changed children in the geometry batch. Resize measurement uses that same
  owner. Test rapid expansion without settlement before resize to catch a
  first-paint gap that ordinary paging misses.

- 2026-10-18: `TranscriptWindowController._geometry_update` measures pinned
  archive layout before the batch publishes a paint. `OutputPanel._follow_pinned`
  owns generation, attachment, startup, user-intent, and live-edge validation;
  deferred follow and measured geometry use that owner. A deterministic mounted
  regression grows a range spacer inside the geometry batch and checks the
  new live maximum before another paint. Delay scenarios assert continuous
  code visibility after the first visible code row and exact accepted source
  bytes through recovery. Keep the 12-second watchdog: old-runtime failures
  do not justify raising it. A single delay case can pass while a matrix
  leaves a pinned gap, so retain the deterministic geometry regression.

- 2026-10-18: Bounded transcript result pages do not imply bounded SQL work.
  `_TRANSCRIPT_VIEW` computes revision selection and `ROW_NUMBER()` before
  page or identity filters. Audit page, lookup, extent, and per-entry mount
  boundary resolution as separate costs. Search jumps must map displayed
  offsets with `transcript.anchor.source_offset_at`; adding visible UTF-8
  lengths to raw source starts fails after Markdown or ANSI removal. See
  `docs/reports/2026-10-18-transcript-history-audit.md` for measurements.

- 2026-10-18: Streaming scroll tests need a real archive session before
  calling `write_output`. Use `make_store` from `test_transcript_store` and
  `make_app` plus `ready` from `test_transcript_rollout`. A bare mock CLI
  cannot return the database/session pair from `preflight_output_history`;
  startup fails and output drops before capture. Wait for `ready(app)` before
  installing scroll callback mocks, and close the database after app teardown.

- 2026-10-18: Batched archive geometry must process changed widgets through
  `Widget._check_refresh()` before `Screen._refresh_layout()`: Textual 8.2.8
  otherwise defers ancestor arrangement-cache invalidation until idle.
  Keep mutation, invalidation, measurement, and source-row compensation in
  one `App.batch_update()` scope. `_mount_ordered` enters `parent.app._context()`
  across registration and mount acknowledgement so child composition inherits
  app context. Context-free mounted regressions check archive-owned charges,
  rather than aggregate live-shell ledger totals. Pin a removal fixture's
  target until its measured reconciliation starts; natural refill can evict it
  during setup. Forward candidate pages must locate exact mapped old content
  before reading: a page ending at byte 930 excludes a marker starting at 930.
  `_contains_source_anchor` delegates half-open matching to `segment_position`;
  the locator and commit safeguard bypass source-free, source-end, and
  unmappable fallback anchors. Failed location or omitted-source pages retain
  the old region and release candidate charges. The focused growth and fault
  cases pass; no upstream context-loss trigger is established. Exception
  invariant ILEX-2 recognizes literal `exc_info=True`, not a redacted exception
  tuple. Use its documented `il-ex-1-exempt` comment to identify full traceback
  logging through `_redacted_traceback()`; never expose raw exception text to
  satisfy the checker. The final scoped run has 643 passed, 3 failed, and 16
  benchmark skips; the invariant correction passes alone. Two scroll startup
  fixture failures retain unverified baseline status.

- 2026-10-18: TVV diagnostics distinguish geometry changes from source loss.
  Record range-spacer heights and archive identities at each paint: offscreen
  removal and later spacer/control updates can paint before `restore_anchor`
  applies compensation. A forced context-free `_mount_ordered` reproduces
  `NoActiveAppError` in an unattached code-control `Horizontal`. Textual's
  `MessagePump._context` sets only `active_message_pump`; `App._context` also
  sets `active_app`, which new child message tasks inherit. Two unforced
  probes retain context, so the original upstream trigger remains unknown.
  See `specs/tvv-verification/diagnostic-followup/SUMMARY.md`; fixes remain
  proposed and runtime acceptance remains failed.

- 2026-10-18: TVV replacement work adds `HistoricalEntry.stage` and
  `activate` for hidden preparation and synchronous ownership publication.
  `TranscriptWindowController.pending_retirements` retains saved old view
  identities and charges; `retire_pending` serializes cleanup and retries
  failures. Same-revision page switches must retain mounted caches and row
  indexes. First admission must recheck the host after frame-clock admission;
  renderer bodies can detach during that await. The initial focused cases
  pass, but large-page painted anchors and effects-enabled investigation
  remain unresolved. Do not treat settled geometry as frame acceptance.

- 2026-10-18: Source-anchor drift can occur without streaming. Inclusive
  source-run ends let `resolve_anchor` choose the earlier segment at a shared
  boundary. Three unchanged capture/restore cycles moved scroll 16 to 13.
  Growing code moved an anchored marker six rows in both assistant and
  reasoning channels; reasoning code also flickered. Copy endpoints share
  `projection_offset_at`, so an anchor fix must preserve copy semantics.
  See `specs/2026-10-18-transcript-visibility-viewport-spec.md` (DRAFT).

- 2026-10-18: Audit archive revision replacement at each painted frame, before
  `settle()`. In a mounted code stream, `print(101)` disappeared in 3 of 23
  update frames and returned in the final view. `window.py::_admit_view`
  awaits `_drop` before `_mount_ordered`; settled content and order checks
  missed the visible gap. This probe confirms transient code disappearance,
  not permanent source loss or the cause of reported scroll jumps.

- 2026-10-17: Interrupt key tests need successful archive preflight before
  counting `agent.interrupt` calls. Use `make_store` and the rollout `make_app`
  helper; a bare mock CLI causes storage startup failures that interrupt the
  agent before the key action. Fixtures created with `InterruptOverlay.__new__`
  must set `_modal_registered` to match their simulated modal stack. Unknown
  slash messages belong to `dispatch_input_submitted` under WIRE-UNK-A;
  direct dispatcher tests must assert no warning rather than duplicate it.

- 2026-10-17: `SLASH_CONFIRM` uses the shared interrupt countdown and Cancel
  default. Route Up, Down, and Enter through `KeysService`; renderer and
  selection maps both need the new kind. Check current and queued payloads
  before presenting, and reject a full queue to preserve agent prompts.
  `_confirm_destructive` patches config through lazy `cli` imports; tests must
  patch `cli.load_cli_config` to avoid reading user opt-outs. Confirmed `/new`
  queues the original text directly and retains image attachments.

- 2026-10-17: Test successful `/clear` through `handle_tui_command`, then await
  only workers in group `clear`; waiting for every app worker includes long-lived
  services. Use `make_app` and `ready` from `test_transcript_rollout` with a real
  archive transition in the threaded `new_session` callback. Assert retired views
  leave `OutputPanel.walk_children()`: Textual keeps `is_mounted` true after
  removal, so that flag does not prove current membership.

- 2026-10-17: `TranscriptWindowController._begin_navigation` orders seeks,
  page controls, segment paging, spacer seeks, and return-to-live before
  asynchronous lookups. `request_id` alone orders reconciliation too late:
  an older lookup can otherwise replace a newer completed navigation.
  Recheck navigation validity after cancellation waits and cached segment
  lookups. Regressions use thread events to hold `lookup_entry` or
  `locate_segment` until the newer navigation completes.

- 2026-10-17: Session transitions wait beyond `shutdown_drain_ms` while the
  archive writer remains healthy. That shutdown interval is a receipt health
  check, not a session commit deadline. A failed or stopped writer raises
  `CaptureStopped` and retains the parent transition gate for Retry. Test a
  delayed receipt with an event-controlled `TranscriptStore.append_batch`
  and a short injected policy interval. Set `service.policy` as well as the
  store and writer policy: `make_capture` overrides only the latter two.

- 2026-10-17: Custom image `render_line` fallbacks must pass `self.rich_style`
  to `Strip.blank` and text `Segment` objects. Textual's monochrome filter
  dereferences every segment style; pending thumbnail blanks without a style
  crash painting. `InlineMediaWidget.on_mount` tolerates controls removed by
  teardown before its queued callback runs. Preview thumbnails require
  `InlineThumbnail(path, index=0)`. Mounted regressions mock `_prepare` to
  avoid network work. OSC tests need an active app and must check driver
  serialization, rather than the obsolete stdout writer path.

- 2026-10-17: `/clear` awaits `cli.new_session` in a thread. Archive session
  preflight can raise `TimeoutError`; catch reset failures inside the async
  command body to prevent fatal `WorkerFailed`. Restore faded message opacity,
  composer focus, and the animation guard. Preserve transcript failure gating:
  `TranscriptService.retry` owns reopening the failed transition.

- 2026-10-17: Archive display parity fixes. `ArchiveParser._style_prose_line`
  honors both markdown switches (`response_flow.MARKDOWN_ENABLED` read at call
  time, and `app._markdown_enabled`); its `panel.app` is None, so the base
  method cannot see the app. `ArchiveParser(reasoning=True)` flushes the block
  buffer per line, like `ReasoningFlowEngine`; setext and table lookahead are
  off for reasoning. `copy_archive(flash=...)` calls `HistoricalEntry.flash_copy`
  only after a completed copy; `--copy-flash` uses `outline`, not `border`, so
  the reserved row count stays exact. Test helpers: `tests/tui/_archive_stream.py`;
  `tests/tui/_non_archive.py` is deleted.
- 2026-10-17: ACC implementation is complete; scoped acceptance passes.
  `HistoricalEntry.set_code_collapsed` changes local code presentation without
  hiding the control row. `code_can_toggle` checks descriptor ownership and
  complete logical rows. Use Rich `Text` for `[Copy]` and toggle labels:
  Button markup otherwise consumes the brackets. Keep the archive entry ID
  before an activation; disposal clears the old view descriptor. Textual's
  `workers.wait_for_complete([])` waits for all workers, including long-lived
  display workers. Await an explicit generator of copy-worker waits instead.
  Empty sealing segments in earlier captures can carry one phantom logical
  row; descriptor geometry excludes their row charge. Code entries in a
  reasoning channel still need the `REASONING_CONTINUED` header; the code
  branch of `HistoricalEntry.compose` yields it first, and
  `projected_widget_count` charges it. See
  `specs/spec_archive_code_controls.md` and `specs/acc-verification/`.

- 2026-10-17: ATM archive navigation tests seed entries with the existing
  `batch` fixture before startup and await `_archive_anchors` or the
  `history-browse` worker. Archive cursors use entry sequences; the legacy
  DOM array-index clamp has no archive equivalent. The test-local
  `archive_app_factory` fixture in `test_browse_minimap_lifecycle.py` wraps
  the existing `make_app` owner and retains per-test browse settings.
  Resume output checks must start a user turn, flush, and use the existing
  `produce`/`settle` helpers before reading composed screen text. See
  `specs/aod-verification/test-migration.md`.

- 2026-10-17: Retain the IO service before entering
  `HermesApp._process_messages_loop`: `on_unmount` can remove registry
  attributes before the loop returns. Cleanup must use the retained service.
  Reduced motion leaves `ThinkingWidget._label_timer` as `None` when no
  effect subscription is needed. A partial-stream assertion must include
  `StreamPresentationInput.pending_raw`, which retains the provisional final
  grapheme. Disable typewriter pacing when testing retention independently
  of animation timing. The keymap card owns minimap shortcut help through
  `_KM_BROWSE_ROWS` shared by both widths; test mounted content instead of
  importing a nonexistent browse-only overlay. See
  `specs/aod-verification/preexisting-fixes-plan.md`.

- 2026-10-17: PTC starts archive capture in successful preflight and logs
  pre-capture drops. `StreamIngress.clear_preflight_failure()` waits on the
  admission condition with the shutdown drain budget, then clears the latch
  before preflight creates a writer. Headless Retry fixtures can use the real
  `Button.press()` event path when the horizontal failure row puts Retry
  outside the visible click region. Inspect `screen._compositor.render_strips()`
  for composed screen text; `Screen.render_line()` does not show child content.
  `ArchiveParser.new_entry` preserves startup `status` across paragraphs,
  while `projection_kind` retains the grammar kind. `bind_turn_entry` keeps
  startup status off response shells. Response maps retain user entries for
  unload tracking; `_entry_order` excludes those user descriptors from the
  response shell key. Removing user entries breaks existing unload tests.
  Live probes must wait for idle before final order checks. CLI `run()` must
  defer the skills-print flag to the Textual startup worker. See
  `specs/spec_archive_pre_turn_capture.md` and `specs/ptc-verification/`.

- 2026-10-17: SRJ-1. `OutputPanel.watch_scroll_y` keeps `PINNED` on a downward user move at the live
  edge, even when more than two rows remain, because the stream can grow between wheel ticks. Tests
  stage the lag with `output.scroll_to(...)` (programmatic, clears the user token, keeps the state)
  and then call `_scroll_by_user`. Spec: `specs/2026-10-17-scroll-rejoin-pinned-downward-spec.md`.
- 2026-10-17: A pre-set cleanup-completion event cannot prove a new forcing
  log worker has run. Initial HUP forced-exit acceptance exposes this race:
  `os._exit` can run before the healthy logger writes. The HUP amendment
  uses a bounded worker join, then an event wait within the remaining
  shared monotonic budget. Pass 7 approves that amendment; its regression
  fails before the fix and passes afterward. Watchdog test time stubs must
  provide `monotonic` as well as `sleep`. Live retries remain deferred.

- 2026-10-17: A first painted "Type a message" prompt does not prove input
  readiness. Real-terminal probes need the existing harness's two-second
  startup settle and a synthetic prompt echo before Enter. Preserve failed
  readiness attempts separately from valid behavior trials. For key order,
  poll exact composer text and painted text within a bounded wait; a fixed
  200 ms capture can sample stale state or paint under the known latency gap.

- 2026-10-17: The initial HUP worktree patch guards the complete signal handler with a
  nonblocking lock. Main-thread signal masking alone permits Python handler
  re-entry through an unmasked worker. Schedule exit on `App._loop`; retain
  the process-lifetime `_tui_run_started` flag after app references clear.
  Watchdog logging and cleanup need a separate daemon thread; only completed
  cleanup sets its completion event. CLI test module resets can leave a
  collected `cli_module` different from the module used by helper imports;
  compare focused failures against unchanged source before attributing them.

- 2026-10-17: Thinking labels read admitted service activity on each state
  tick and refresh stall timing while a tool runs. Standalone `__new__`
  fixtures need one stable app across activation and ticks. Set an unmounted
  `_label_line` to `None` for state-only tests: `_LabelLine.update_static`
  needs Textual visual conversion. Transcript-enabled service fixtures need
  a real `TranscriptPolicy`; mock byte limits fail canonical slicing.

- 2026-10-17: `HermesInput._on_key` resolves `_ARRIVAL_ORDER_KEYS` through
  `App._check_bindings` before printable events can overtake bubbled edits.
  Restore cursor blink and the key activity timestamp when stopping an edit.
  Pin the private API signature. Trace `_replace_via_keyboard` for TextArea
  printable insertion; `insert` is not that path. For mounted focus tests,
  wait for deferred startup focus before selecting and checking the target.

- 2026-10-17: Textual 8.2.8 `LinuxDriver` starts `textual-input` as a non-daemon
  thread (`drivers/linux_driver.py:295`) and stops it only in the `finally` of
  `App._process_messages`. A `KeyboardInterrupt` raised from a signal handler
  (the TUI path of `cli.py` `_signal_handler`) can leave the process alive in
  `threading._shutdown` after a terminal hangup; schedule `app.exit` on
  `app._loop` instead (spec `2026-10-17-tui-hangup-exit-spec.md`). The
  `OutputPanelScrollBadge` hides while `scroll_state` is still `anchored`
  (pending count reset), so test follow state from `scroll_state`, not the
  badge. While streaming, `OutputPanel.action_pause_scroll` toggles: calling
  it on a pinned pane anchors it. The action does nothing while idle.
- 2026-10-17: Custom widget and app attribute names can clash with Textual
  8.2.8 internals. `Widget.log` is a read-only property, so `self.log = ...`
  raises `AttributeError`. `App._timers` is the set that `set_interval`
  adds to, so a dict named `_timers` breaks `on_mount`. A widget that drags
  with `capture_mouse()` needs `ALLOW_SELECT = False`; otherwise the screen
  also starts a text selection on mouse down. Pass `markup=False` to
  `notify()` when the message contains user text, because an unmatched
  closing tag such as `[/x]` raises `MarkupError` in the toast render.
  See `scripts/demo_stream_effects.py::Slider`.

- 2026-10-16: `startup_compositor.py::PreparedStartupBanner` prepares static
  strips per playback and keeps one selected logo conversion. `compose`
  returns a visual whose paint path only reads prepared strips; `.plain`
  joins original row fragments on demand. The reference splice remains in
  `cli.py`; unsafe geometry, tabs, folding, and overlap use that reference.
  Fresh, prelaunch, cached, and post-fade paths share `_process_raw_frame`.
  Playback tests must supply a resolved template: a mock artefact event can
  leave it unset and exercise only the legacy conversion. Assert displayed
  frames instead of reference-splice calls after composition is replaced.
  The frozen scratch candidate preserves selection evidence; the snapshot
  test checks its production copy. See
  [composition evidence](../../specs/startup-composition-verification/SUMMARY.md).

- 2026-10-16: External startup recorders must pin the existing public Hermes
  executable. `uv run --no-project --with ...` can put a temporary Hermes
  executable first on PATH; `shutil.which("hermes")` then measures another
  environment. Record the child interpreter, loaded module paths, and
  distribution versions. Exit-time metadata can be absent when an early
  readiness shutdown needs a forced kill; treat that evidence as incomplete.
  Request runtime metadata with a child-only signal after the observation
  window, before teardown. Resolve the pinned py-spy executable before the
  spawn timestamp so package-runner setup stays outside sampling overhead.
  Classify hero/logo cache lookups from the key: logo lookup runs outside
  `_produce_logo`. Replay retained PTY bytes separately from measurement;
  exclude and repeat trials that overlap verification load.
  See [launch measurement](../../specs/startup-launch-verification/SUMMARY.md).

- 2026-10-16: Startup performance probes must time TTE's intentional sleep
  separately from iterator work. Measure prelaunch frames even when playback
  cannot adopt their generator. `cli.py` imports logo cache loading as
  `_load_logo`; record hero and logo lookups separately. Wait for the startup
  entry method to return before taking an aggregate snapshot, then join
  producers before cache writers. An AST import hook must use a single
  underscore for its helper global: class bodies mangle double underscores.
  TTE 0.14.0 and 0.14.2 expose no module `__version__`; record distribution
  metadata and the loaded module path. Record a probe tmux pane PID before
  capture; server shutdown can leave an interrupted startup process alive.
  Send SIGTERM only to that recorded process during cleanup. See
  [performance evidence](../../specs/startup-tte-performance-verification/SUMMARY.md).

- 2026-10-16: Startup TTE timing uses the hero resolver's rate, clamped to
  Textual `MAX_FPS`. `_with_startup_rate` aligns hero, logo, and prelaunch
  params; `_frame_rate` now participates in the frame cache key. A producer
  cut by `max_wall_s` warns and skips cache write-back; a `max_frames` cut
  warns and remains cacheable. The playback completion log counts normal
  `set_frame` calls, including post-fade frames, with monotonic elapsed time.
  Startup tests that patch the skin must also supply plain logo assets;
  a `MagicMock` logo can disable the logo cache key and hide cache assertions.
  Join producer threads before cache writers while cache mocks stay active.
  The startup budget probe uses TTE 0.14.0 from the lockfile; local 0.14.2
  must not replace that gate. See
  [startup timing evidence](../../specs/startup-tte-verification/SUMMARY.md).

- 2026-10-16: SER-1 compaction in `hermes_cli/stream_effects.py`:
  `register_token_tui` creates records only for the last
  `STREAM_EFFECT_POLICY.active_clusters` (256) non-space clusters; a larger
  arrival settles its prefix at once. `_append_source` merges a style run
  that continues the previous span, so one-character styled tokens do not
  keep one span each. `_render_records` builds one plain string plus spans
  instead of slicing `Text` per record. Gotcha: `Text` slicing calls
  `divide` over every span, so per-record slicing was quadratic; a fresh
  8,192-character styled render took 46 s before this change. Gotcha:
  `Text.from_ansi` drops an OSC 8 link that ends with BEL; build expected
  styled text from `StreamPresentationInput` units. Consumers append a
  cursor to the returned `Text`, so `render_tui` must return a new object.
  Probe: `specs/stream-effects-verification/rendering_probe.py`.

- 2026-10-16: SEA archive presentation lives in
  `transcript/presentation.py` (`ArchivePresentation`, owned by
  `TranscriptWindowController.presentation`). The controller gates each new
  revision in `reconcile` with `eligible()`, which runs before `_admit_view`.
  The old revision stays mounted until reveal covers every consumed and
  shown source range. The gate also waits on a current-turn source in
  `_display_sources` that `set_live_tail` has not delivered yet: reconcile
  can run before the first tail delivery. Tail snapshots are the
  watermarks; the accepted end is the projected offset plus the UTF-8 size
  of the pending text. A gap below the offset is read from the store after
  the projection receipt. Effects drop shown text with
  `StreamEffectRenderer.drop_prefix_tui`. Gotchas: the archive grammar
  commits tables once, as prose, so they do not grow by revision. Code
  grows by one revision per line. A disabled presentation must return
  `True` from `eligible`, or entries never mount. Tests reveal by draining
  `source.pacer._buf` into `pacer._on_reveal`
  (`tests/tui/test_archive_stream_effects.py`).
- 2026-10-16: SER adds sampled-time effects and one incremental presentation
  input owner. See [frame scheduling](references/frame-scheduling.md) for
  APIs, grapheme/control boundaries, and consumer timer retirement.

- 2026-10-16: `ReadFileRenderer` owns completed built-in `read_file` bodies.
  Run `classify_tool_failure` before `read_file_content`, and decode only the
  outer envelope. Use a renderer-local `ToolPayload` copy so base clamping,
  row counts, and body copy use decoded lines. Keep `_renderer_output_raw`
  and `_build_panel_payload` on the original envelope for overrides and
  revert. Register the base widget as `("log",)` in `RENDERER_SLOTS`.
  Empty content must bypass the base clamp path to keep the existing empty
  message. Exact built-in matching needs an `il-mcp-1-exempt` reason;
  MCP names have no built-in read envelope contract. Start mounted test
  callbacks after Textual activates the app. Terminal probes must echo the
  user message, start the agent turn, and wait for start-panel mounting.
  Archive source checks use the bound view's `archive_entry_id`, not an
  assumed attempt key. See
  [RFB evidence](../../specs/read-file-body-verification/SUMMARY.md).

- 2026-10-16: SEN adds one prepared nameplate frame per sampled revision and
  isolated consumer copies. See [frame scheduling](references/frame-scheduling.md)
  for invalidation owners, palette lifetime, and paired benchmark details.

- 2026-10-16: SET adds identity-scoped inline retirement, cooperative runner
  stop, and IO's pre-driver shutdown drain. See the producer-retirement
  section in [frame scheduling](references/frame-scheduling.md) for ownership,
  cancellation, thread-start behavior, and the mounted/PTY test procedure.

- 2026-10-16: SEC-1 gives effect parameters one owner: `STREAM_EFFECT_SCHEMA`
  beside `_EFFECT_MAP` in `stream_effects.py`.
  `normalize_stream_effect_config(cfg, effect=None)` accepts public or
  flattened fields, returns flattened fields, and logs at most one warning.
  Readers merge only public fields before normalization; constructors use
  the first registered class in their method resolution order. Subclasses
  read normalized `_cfg`, with no copied defaults. `DEFAULT_CONFIG` keeps
  literal defaults to avoid importing the TUI; SEC tests compare every
  parameter and the effect-name comment. Restore reader tests by importing
  `widgets._stream_effect` and patching `_resolve_skin_path` to the fixture.
  Removing the reader's silent catches also requires removing its exact
  `_IL8_SPECIFICITY_BASELINE` entry. Timing remains SER-3's scope.
  For integer strings, remove leading zeros and check significant-digit
  length against the field's bounds before calling `int()`. Python 3.11's
  digit limit otherwise rejects valid zero-padded values. Regression tests
  use explicit expected numbers rather than converting that input again.
- 2026-10-16: GlitchMorph defaults to 20 steps, and its render stages scale
  with `_morph_steps` (70% / 40% / 10% bounds; 7 / 4 / 1 at 10 steps), so a
  longer morph slows every stage. `_NEO_SYMBOLS` contains `_`, `\`, and `#`, so
  tests must classify GlitchMorph stages by span style, not by glyph.
  SEC (`specs/2026-10-16-stream-effects-config-spec.md`) plans one schema owner.
- 2026-10-16: Transcript plain fallback (`parser.py` `_buffer_plain`) joins
  stream pieces and projects at a newline or `PLAIN_FLUSH_BYTES`. One piece per
  segment showed one row and one "Formatting fallback" label per token.
  `replay.py` shows the label once per run of fallback segments. Fallback text
  now appears in bursts of up to 256 bytes. A single line over about 8 KB
  triggers the fallback. A prose fallback ends at that line's newline
  (`_leave_plain_fallback`) so later lines keep formatting; a code fallback
  stays plain. `_prev_raw` resets to `""`, not `None`, because
  `ResponseFlowEngine` calls `.strip()` on it once formatting resumes.
- 2026-10-16: `CharacterPacer` (SEP-1) subscribes to `AnimationClock` as a
  projection with no interval, so it drains on every policy frame (30 Hz).
  A callback emits `1 + floor(elapsed / interval)` units; overdue time clamps
  to `max(2 frame periods, 2 char intervals)`. Scheduled callbacks carry a
  generation; `_stop_timer` increments it first, so a stale queued tick
  reveals nothing. Direct `pacer._tick()` calls pass no generation and still
  run. Test with a real `AnimationClock(clock=fake)` and a weakref-able app
  object that exposes `_anim_clock`; `MagicMock` apps take the
  `set_interval` fallback path instead.
- 2026-10-16: Long pytest runs need incremental result files, not only redirected
  console output: pytest defers its failure list until the final summary.
  `specs/fri-verification/result_log.py` records controller reports as JSONL
  with node IDs, phases, outcomes, and UTC timestamps. Line buffering preserves
  completed reports after a process timeout; a missing finish event marks an
  unfinished run. See the FRI evidence for the verified timeout procedure.

- 2026-10-16: `scripts/demo_stream_effects.py` drives real renderers outside
  `HermesApp`: pass `clock=` to `make_stream_effect`, call
  `register_token_tui`, `advance_tui(now)`, then `render_tui(buf, accent, text)`.
  Panes rebuilt with `remove_children()` + `mount_all()` must not reuse widget
  IDs, because removal finishes later (`DuplicateIds`). Set `propagate=False`
  on the `hermes_cli.stream_effects` logger in a standalone app, or the
  normalize warning reaches stderr under the TUI. The config `color` key is
  not read by `_stream_effect_cfg`; `_NIER_CHARS` is unused (nier samples
  `_SCRAMBLE_CHARS`).

- 2026-10-16: Trace assistant animation through archive IO before tuning
  `LiveLineWidget`; the archive preview currently bypasses its pacer and
  stream effects. Effect `tick_tui()` returning False can still leave future
  Generator work. Renderer benchmarks need fragmented tokens and settled
  prefixes; a single-token GlowSettle benchmark hides token-span growth.
  See [stream-effect audit](../../docs/reports/2026-10-16-streaming-text-effects-audit.md).

- 2026-10-15: `file_result_model.py` owns TUI interpretation of `read_file`
  content and `search_files` envelopes. Summary parsing, classification, and
  `SearchRenderer` share its four modes. Strip guardrail suffixes before
  end-anchored truncation trailers; preserve hint text inside match content.
  File and count virtual rows use `("row text", "hit", path, None)`.
  A real truncated-content probe needs positive `context`: the producer's
  zero-context fetch is capped at `limit + offset`. FRI runtime evidence
  records the pre-existing raw read body despite its corrected size summary.
  See [FRI evidence](../../specs/fri-verification/SUMMARY.md).

- 2026-10-15: Make the repo directory the canonical edit location. Move
  architecture detail and inline history into linked references. Preserve
  the existing guidance. Directory symlinks share updates across agents.

- 2026-10-15: Implement order-2 tool identity projection and response retirement.
  `cli.py` owns identity slot selection and its generation-state lock.
  `services/tools.py` owns `exact_only` selection and generation-removal
  acknowledgements; `services/stream_ingress.py` owns the projection barrier.
  A same-turn stream reset preserves admitted generation mounts. See
  [order-2 evidence](../../specs/order-2-verification/SUMMARY.md).

- 2026-10-15: Textual assistant fragments bypass the CLI line buffer and
  speculative Markdown formatter. `_emit_stream_text` preserves filtering,
  metrics, and first-response handling, then calls `io.write_output`.
  `_flush_stream` recovers retained reasoning text before `io.flush_output`.
  The archive parser owns line assembly and resource fallback. See
  [order-3 evidence](../../specs/order-3-verification/SUMMARY.md).
- 2026-10-15: Historical PTC defect: capture began at the first user turn and
  earlier output reached no widget. PTC now starts capture in preflight. See
  [PTC](../../specs/spec_archive_pre_turn_capture.md).

- 2026-10-17: `StartupBannerWidget` measures visual geometry before choosing
  paint-only updates. See the ownership note above and the timing-check
  entry in [tmux audit](references/tmux-audit.md#changelog).

- 2026-10-17: Live tmux driving facts (binding-order race for BSpace, scroll-lock
  rejoin with grouped wheel ticks, `/copy` OSC 52 in pane bytes, probe dump cost)
  are in the [tmux audit](references/tmux-audit.md#changelog) changelog.
- 2026-10-17: `make_live` in `test_stream_ingress.py` builds a real `SessionDB`, `TranscriptStore`, and `ArchiveWriter` (set `history.store`, `history.writer`, `history.ready`). A bare `SimpleNamespace` app also needs `_svc_tools._tool_views_by_id` and `_output_panel.history_window` stubs, or projection latches `fail('projection')`. Each test needs its own `tmp_path` (autouse fixture). Do not set `history.enabled = False`: the storage-disabled path is being deleted in AOD.
- 2026-10-17: `tests/tui/_archive_stream.py` owns archive-display test helpers: `stream(app, pilot, chunks, end=)` starts a user turn and streams output; `turn_entries`, `turn_prose`, `reasoning_text` read `HistoricalEntry` views (the window unloads old ones, so use `stored_prose` for long turns). Reasoning entries carry `metadata["channel"] == "reasoning"`; code entries have `projection_kind == "code"`. Unsealed streams show no text until the next line or flush. Removing `history.enabled` from a bare `make_live` app fails: admission needs a real archive store.
- 2026-10-18: Do not read widget geometry (`panel.region`) from a Python signal handler in a running Textual app. The handler runs between bytecodes of the main-thread loop; `Widget.region` can start a full arrange inside an arrange in progress. Inferred cause of a `KeyError` from `Widget._box_model_cache` (`<LRUCache size=17 maxsize=16>`) in 2 of 119 STE-T8 runs. Schedule the read with `app._loop.call_soon_threadsafe` instead (specs/2026-10-18-eaf1-verification-batch-b-spec.md, EAFB-1).
- 2026-10-19: Cancelling a task while it awaits `Widget.remove()` stops the app with `return_code` `None` and no traceback: the cancel goes through the `AwaitRemove` gather into the app's own `call_next` wait. `TranscriptWindowController` now runs each awaited remove plus its cleanup through `_shield()` (task kept in `_shielded_cleanups`; `_run` gathers that set before `reconcile`). `_remove()` logs a failed remove with `_redacted_traceback()` and re-raises. `_scroll_navigation` drops a queued direction when the pane is `PINNED` at pickup: user movement always leaves the pane unpinned when it queues, so a pinned pane means a later rejoin replaced the intent. Test pattern: gate `TranscriptWindowController.reconcile` on an `asyncio.Event` to hold a `load_page` open (`tests/tui/test_esc_abort_live_follow.py`; spec EAF-1 Step 2 and Step 3).
- 2026-10-20: An explicit `Screen._refresh_layout()` lays out the screen, but queued widget events (`Resize`, `Show`, `InvokeLater` callbacks) have not run yet. Their handlers can still change heights. Code that measures positions right after the layout can be off by a row compared with code that waits for `call_after_refresh`, which waits for the timer layout and lets those events run (THQ-D10). To list queued events, read `node._message_queue.values` (Textual's own `textual._queue.Queue`, not `asyncio.Queue`).
- 2026-10-20: Textual 8.2.8 `Widget.arrange` caches by `(size, _nodes._updates, optimal)`, so a child's margin or class change does not invalidate the parent's arrangement. Only the child's `_check_refresh()` on its next idle clears the ancestor caches. An explicit `Screen._refresh_layout()` before that idle places the child at its old row (THQ-D10: a removed `history-paragraph-gap` moved the reader by one row). Call `_check_refresh()` on widgets with `_layout_required` first (`TranscriptWindowController._serve_pending_layouts`).
- 2026-10-20: Textual 8.2.8 costs that grow with a widget's height, not with visible rows: `Widget._set_dirty()` without regions adds every row number to `StylesCache._dirty_lines` (`set_dirty(self.size.region)`), and `SpatialMap.insert` appends the region to one bucket per 100×20 grid cell. At 30,700 rows they take 0.21 ms and 0.39 ms plain, but 3.50 ms and 3.02 ms under `tracemalloc`. `StylesCache.render_widget` re-renders any row missing from `_cache`, so a `clear()` already invalidates every row. Do not time paint paths while `tracemalloc` runs: the history benchmark paints about four times slower under it (THQ-D8 profile).
- 2026-10-20: Python generation 2 collections scan every tracked object; in the history benchmark, startup objects are 83% of each scan (about 27 ms per collection). `hermes_cli.tui.gc_policy.freeze_startup_heap()` runs once through `call_after_refresh` in `HermesApp.on_mount` and drops collections to about 5 ms; `on_unmount` calls `release_startup_heap()`. Never freeze after a history load: unloaded widgets have reference cycles that a freeze keeps forever (THQ-D13).
- 2026-10-24: `scripts/demo_stream_effects.py --chrome` (`ChromeMotionDemo`) hosts production
  `AssistantNameplate`, auto-title `TitledRule`, `StatusBar`, and `SpinnerService` outside
  `HermesApp`. The host declares the app reactives that `StatusBar.on_mount` watches, plus
  `status_cwd` and `status_attachment_count_hidden`; it binds
  `HermesApp._refresh_live_response_metrics` with `MethodType` and
  `_response_metrics_active=False`. Textual dispatches `on_mount`/`on_unmount` once per class
  in the MRO, subclass first, so a subclass handler must not call `super()`. During shutdown
  Textual removes the screen before `App.on_unmount`, so an app-owned frame timer can fire
  against a missing DOM; return early when `not app.is_running`. Stopping
  `_frame_status_handles` does not hide `#spinner-overlay`; `HermesApp.watch_agent_running`
  hides it. Importing `run_agent` loads the repository `.env`, so construction guards in
  tests check `sys.modules` instead of importing it. See
  [CMD-T1 evidence](../../specs/chrome-motion-demo-verification/cmd-t1/SUMMARY.md).
- 2026-10-24: A host app outside `HermesApp` that uses `AnimationClock` decoration needs
  the production `_HermesScreen` (`frame_screen.py`) as its default screen. Its layout
  refresh calls `app._sync_frame_status()` and `clock.visibility_changed()`. With Textual's
  default `Screen`, a decoration subscribed before layout (the nameplate) keeps
  `eligible=False` and never ticks until another owner calls `visibility_changed()`.
  Textual dispatches decorated `@on` handlers subclass first through the MRO;
  `event.prevent_default()` in a subclass handler stops the base class handlers for that
  message. `AssistantNameplate.transition_to_idle` holds the active label until 5.0 s after
  `transition_to_active`; `mark_error()` (the error-flash entry) has no production caller.
  See [CMD-T2 evidence](../../specs/chrome-motion-demo-verification/cmd-t2/SUMMARY.md).
