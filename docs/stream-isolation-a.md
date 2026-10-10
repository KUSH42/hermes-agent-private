# Textual stream isolation A

Textual reader callbacks now submit bounded events without waiting for the UI
or archive receipts. One admission worker captures required content. The event
loop applies visual changes through one outstanding wake.

## Ownership and behavior

`services/stream_ingress.py` owns detached events, admission sequences, preview
batching, failure latches, reader identities, and visual delivery. Events retain
session, capture, turn, and attempt identity. Provider workers bind identity before
request delivery. A retired reader cannot retag output or interrupt its replacement.

`TranscriptPolicy.stream_ingress_events` owns the event limit. `ResidentLedger`
charges detached payloads, source workspace, queued projections, and live output.
Live output releases its charge after consumption. The worker transfers reserved
source workspace before capture. Required overflow interrupts and records an
incomplete capture. Optional preview loss preserves complete execution arguments.
Local terminal pipes retain interruptible backpressure.

The UI drain applies at most `DRAIN_EVENTS` events or `DRAIN_SECONDS` of work.
The ingress module owns both values until Frame pipeline B defines shared cadence.
Textual delivery enters `App._context()` before mounting widgets or starting timers.
Accepted completion can display after turn-end capture; new readers cannot append
content to that closed turn. Tool completion preserves parser selection and the
resolved execution outcome. Large bodies remain archive-backed.

Session preflight gates reader admission and drains the accepted prefix before
archive publication barriers. Same-session resume preserves pending delivery.
Child capture reopens after binding. Immutable copy snapshots retain their cutoff.
Shutdown shares one deadline across ingress and archive workers.

## Verification

[The verification record](stream-isolation-a-verification.json) preserves counts,
corrective checks, skips, and evidence locations. The baseline reports 529 passed,
0 failed, and 32 skipped. The complete verification pass reports 554 passed,
9 failed, and 32 skipped. All eight deterministic failures pass after corrections
in individual runs. The viewport overlap failure passes on its first rerun and
remains recorded as intermittent. No third complete pass runs.

The new files contain all 29 named spec tests and seven additional regressions.
Blocked UI and writer fixtures exercise 698 chunks. Wake batching exercises 10,000
submissions. Additional checks cover real Textual projection, live-consumer charges,
pipe pressure, legacy transitions, stale readers, closed-turn completion, and rejection before
producer detachment. The first sizing regression exposes copying before queue
limit rejection. The corrected five-test sizing check passes.
Three provider callback compatibility checks pass.

The 32 skipped tests are opt-in resource measurements from Output-history B/C.
Their earlier evidence remains in [Output-history C](output-history-c.md).
The whole TUI directory is excluded by project instructions. The whole repository
suite and live proxy replay do not run. The connection closing peer is unverified.
An initial provider compatibility command used an incorrect class selector;
the corrected selector runs all three checks.

## Documentation and maintenance

The concept note still requires worker publication through `App.call_from_thread`.
The approved spec replaces that blocking reader boundary with ingress delivery.
The UI still owns axis changes. The concept note remains unchanged; its publication
wording needs a separate factual update.

The source and repository TUI skill copies have pre-existing differences.
Both copies receive the new reusable guidance without replacing unrelated text.
Existing unrelated silent catches remain in `cli.py`, `run_agent.py`,
`agent/chat_completion_helpers.py`, and `agent/codex_runtime.py`.
New exception paths re-raise, log redacted tracebacks, or state explicit exemptions.
No dependencies change. Skill and memory updates record the context caveat and
external acceptance boundary. No feedback or user memory is added because the
work produces no new user correction or preference.
