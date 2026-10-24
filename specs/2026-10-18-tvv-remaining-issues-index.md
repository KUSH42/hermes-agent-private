# TVV remaining issues — Spec index

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `aa8729036042e98e1467e42e46134a8dfe226887`
**Concept owners:** See the owner map below and each child spec.
**Addresses:** Remaining TVV-T1, TVV-T4, and TVV-T5 work
**Test files:** Owned by the child specs and parent integration procedure.
**Estimated tests:** See child estimates; existing matrix cases are strengthened.

## Scope and current state

This index links five bounded continuation specs. It adds no behavior
requirement or second execution list. The
[parent TVV spec](2026-10-18-transcript-visibility-viewport-spec.md)
retains shared frame criteria, replacement/anchor contracts, integration
acceptance, and review history. The children own the remaining proposed
changes and diagnostic procedures. No runtime code or tests change in drafting.

The [approval evidence](tvv-verification/approval-followup/SUMMARY.md) reports
645 passed, 16 benchmark skips, and passing terminal replay. Painted-frame
review still fails. Both isolated 80×24 delay cases end pinned 61 rows below
the live edge. Context-loss trigger, baseline provenance, resize cause/repair,
and headless input delivery remain unresolved. No new run changes that state.

The split separates evidence attribution, harness delivery, pinned runtime
repair, and two cause investigations. Each scope can receive an independent
review. The unresolved causes remain unresolved after the split. Original
TVV-1/TVV-2 requirements and every existing finding remain in their owners.

## Spec and owner map

Use this map to find each remaining issue and its execution table.

| Spec | Owns | Parent consumer | Outstanding finding |
| --- | --- | --- | --- |
| [TVP: baseline provenance](2026-10-18-tvv-baseline-provenance-spec.md) | Historical attribution and new-run manifests | TVV-T1; manifests for child runs | Exact isolated invocation and before-fix attribution unknown; two timeouts |
| [TVC: context trigger](2026-10-18-tvv-context-trigger-spec.md) | Natural context-loss diagnosis | TVV-T4 | Forced protection passes; original trigger unknown |
| [TVI: headless input](2026-10-18-tvv-headless-input-spec.md) | Focus, PageUp/End delivery, and overflow recovery assertions | TVV-T4 | Headless End delivery unverified |
| [TVF: pinned follow](2026-10-18-tvv-pinned-follow-spec.md) | Delay/finalization assertions and bounded pinned geometry proposal | TVV-T4 | Blank frames and persistent pinned gap; proposed mechanism unconfirmed |
| [TVR: resize diagnosis](2026-10-18-tvv-resize-diagnosis-spec.md) | Correct resize states, source/geometry cause trace, repair gate | TVV-T4 | Mislabeled state and prior anchored blank frames; exact repair unknown |

Shared owners remain unchanged:

| Owner | Contract used |
| --- | --- |
| [Parent TVV-3](2026-10-18-transcript-visibility-viewport-spec.md#tvv-3--classify-remaining-disappearance-and-layout-reports) | Four flows, size/effect matrix, every-paint recorder, dispositions, and terminal comparison |
| [Parent TVV-1/TVV-2](2026-10-18-transcript-visibility-viewport-spec.md) | Replacement, resource retirement, source matching, and compensated geometry |
| [Streaming concept I-1](../docs/streaming-concept.md#i-1--single-chokepoint) | Archive text and preview writer |
| [Output history B](../docs/output-history-b.md#owners-and-behavior) | Source anchors, reservations, and interaction pins |
| [Output history C](../docs/output-history-c.md#contract-owners) | Latest-request navigation, failure preservation, and End live-tail return |
| [Tool concept UX 4/8](../docs/concept.md#ux-guarantees-the-contract-these-intents-create) | Focused-block reflow and live-tool placement |
| [Motion concept](../docs/motion-concept.md) M-3/M-6 (DRAFT) | Existing frame scheduling and text visibility; no new approval |
| [SL-1](2026-10-10-output-pane-scroll-lock-spec.md) with [SRJ-1](2026-10-17-scroll-rejoin-pinned-downward-spec.md) | Follow states and user intent; SRJ-2 keeps Space investigation |
| [TVP new-run manifest](2026-10-18-tvv-baseline-provenance-spec.md#new-run-manifest) | Runtime/harness identity and evidence attribution for continuation runs |

No new shared concept is proposed. The parent's output-history-B amendment
recommendation remains open under that owner's approval rules. No concept
changes in this task. The current dirty working tree is not the isolated
implementation used in the approval evidence; future manifests must record
that distinction before execution.

## Implementation order and dependencies

This order links execution owners; task state remains in those tables.

1. Review the DRAFT children and obtain separate execution authorization.
   Drafting and the previous TVV implementation authorization do not authorize
   these new proposals.
2. Execute [TVP](2026-10-18-tvv-baseline-provenance-spec.md#implementation-order)
   attribution and establish the manifest for each new run. Missing historical
   metadata does not prevent a new correctly labelled diagnostic run.
3. Execute [TVI](2026-10-18-tvv-headless-input-spec.md#implementation-order)
   delivery checks and [TVC](2026-10-18-tvv-context-trigger-spec.md#implementation-order)
   diagnosis as separate scopes. Neither depends on a guessed runtime cause.
4. Execute [TVF](2026-10-18-tvv-pinned-follow-spec.md#implementation-order)
   failing-assertion work and [TVR](2026-10-18-tvv-resize-diagnosis-spec.md#implementation-order)
   corrected-state diagnosis. Preserve a common pre-repair snapshot. Perform
   writes to shared test/runtime files sequentially. Do not use the TVF repair
   as TVR before-fix evidence.
5. Review each exact repair after its diagnosis gates pass. When authorized,
   implement it independently and retain before/after evidence. TVR cites TVF
   if both reproduce the same cause; it does not define another follow helper.
6. Use [parent TVV-T5](2026-10-18-transcript-visibility-viewport-spec.md#implementation-order)
   for combined scoped tests and terminal acceptance. Reconcile child findings
   with all parent criteria, including every-paint continuity, source retention,
   ledger ownership, stale-request protection, and live-tool placement.

## Approval and unresolved work

[TVP](2026-10-18-tvv-baseline-provenance-spec.md#review-continuation--2026-10-18)
is IMPLEMENTED after review pass 15 and authorized execution. The other four
children remain DRAFT.
TVP-T1/T2 implementation is authorized and its
[renewed evidence audit](tvv-verification/remaining/provenance/renewal-validation.json)
passes. TVP-AC1 and TVP-AC2 pass after the inventory and attribution attempt; TVP
procedure acceptance passes after the
[authorized T3 new experiment](tvv-verification/remaining/provenance/new-baseline-b87d5f20/SUMMARY.md).
TVP-T3 completes and TVP-AC3 passes. The other children's criteria remain
unverified. Historical provenance stays unverified; parent TVV-T1 stays
in-progress. Parent implementation stays partial
and acceptance stays failed. No diagnostic inventory, passing
fixture correction, or forced control substitutes for a missing natural cause.
The resize runtime repair remains blocked until its exact cause and repair are
reviewed. Each child lists its remaining findings and acceptance evidence.

Previous TVV passes 1–11 remain recorded in the parent. This split grants no
new review allowance and starts no review loop. The user stopped the previous
loop after pass 11. The drafting request authorizes drafting only. The later
`review fix loop spec 1` request authorizes TVP review passes 12–16; its loop
ends at pass 13 with zero findings and authorizes no execution. The later
`review-fix loop t1 and t2 spec` request authorizes passes 14–18 for TVP-T1
and TVP-T2. The [TVP review record](2026-10-18-tvv-baseline-provenance-spec.md#tvp-t1t2-review-continuation--2026-10-18)
tracks that continuation; it authorizes no runtime execution.

## Draft verification

Draft checks validate local document links, unique task/criterion IDs, DRAFT
headers, criterion evidence rows, and the owner/dependency map. The document
check uses Python `pathlib`, URL decoding, and regular expressions; scoped
`git diff --check` checks whitespace. Runtime
baseline, focused, final, and terminal runs are skipped for this spec-only task.
Skill and memory updates are skipped: these tracked specs own the findings;
no runtime API, new diagnosis, or fact absent from code and Git history is added.

## TVV-T1 baseline collection — 2026-10-18

The user requests `finish tvv1`. A separately attributed
[pre-fix reconstruction](tvv-verification/remaining/provenance/pre-fix-14aa221/SUMMARY.md)
now supplies the missing before-fix evidence. Parent TVV-T1 completes. Its
execution table remains the progress owner. The new run reports 15 passes
and 13 failures, with zero skips and one incomplete 12-second watchdog case.
All 16 investigation cases retain traces and dispositions. Historical dirty
baseline attribution remains unverified; no original evidence is relabelled.
TVP procedure acceptance stays passed. Other children and parent runtime
acceptance remain unchanged. No runtime, test, concept, or deployment changes.
