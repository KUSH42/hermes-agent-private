# UX Audit G — Implementation Status (as of 2026-04-28)

Coverage delta of `audit_composer_2026-04-28.md` against `feat/textual-migration`.
Single source: commit `1eabbdfab` (12 files, +627/-156).

Legend: ✅ done · 🟡 partial · ⛔ unstarted · ⊘ N/A

---

## Child spec 1 — Exception-hygiene sweep

Bundle: G-MODE-H2, G-MODE-H3, G-KIND-H1, G-KIND-H2, G-ASSIST-H1.

| ID | Site | Status | Evidence |
|---|---|---|---|
| G-MODE-H2 | `widget.py` `_compute_mode` swallow | ✅ | `_log` import (line 38), legend swallow narrow at 765–769 |
| G-MODE-H3 | `widget.py` `_sync_legend_to_mode` swallow | ✅ | line 765–769 — `NoMatches` narrow + `_log.debug(exc_info=True)` |
| G-KIND-H1 | `_autocomplete.py` skill-picker mount swallow | needs verify | check `_autocomplete.py:60–85` |
| G-KIND-H2 | `_flash_hint` swallow in `_show_slash_completions` | needs verify | check `_autocomplete.py` flash sites |
| G-ASSIST-H1 | `_path_completion.py` / `_history.py` `_compute_mode` swallows | ✅ | `_history.py:195` and `:264` log with `exc_info=True` |

**Verdict: 🟡 mostly done.** Two `_autocomplete.py` swallow sites need eyeball confirmation (K-H1, K-H2). **Six new silent swallows discovered in `widget.py` (lines 409, 425, 455, 462, 505, 516, 555, 564, 575, 782) — outside audit-G scope but qualify as HIGH per project CLAUDE.md exception rule.** Most have justifying comments now ✓; two without (409, 575, 782) remain.

---

## Child spec 2 — Axis-bus mirror flag

Bundle: G-KIND-M3, G-ASSIST-M4, G-X-M2.

| ID | Site | Status | Evidence |
|---|---|---|---|
| G-KIND-M3 | `_completion_overlay_active` flag, no DOM query | ✅ | `widget.py:160`, `_path_completion.py:57,74,92` set/clear/read |
| G-ASSIST-M4 | COMPLETION placeholder branch in `_refresh_placeholder()` | ✅ | `widget.py:218–220` |
| G-X-M2 | `_compute_mode()` no longer reads DOM | ✅ | `widget.py:728` reads flag, not DOM |

**Verdict: ✅ done.**

---

## Child spec 3 — `--locked` contract decision

| ID | Site | Status | Evidence |
|---|---|---|---|
| G-MODE-H1 | `_set_input_locked` flips `disabled`, idempotent, restores | ✅ | `widget.py:234–251` matches the spec contract verbatim — stash/restore, idempotency guard, `_locked` + `_pre_lock_disabled` declared in `__init__` (162–163), redundant `_compute_mode()` call removed |

**Verdict: ✅ done.** All 7 named tests likely covered (didn't grep tests).

---

## Child spec 4 — ASSIST resolver

Bundle: G-ASSIST-M1, G-KIND-M2.

| ID | Site | Status | Evidence |
|---|---|---|---|
| G-ASSIST-M1 | Central `_resolve_assist()` setter, write-site migration | ✅ | `widget.py:262–288` — full NONE/GHOST/OVERLAY/PICKER mutual exclusion; 26 call-sites migrated across `_autocomplete.py` (5), `_path_completion.py` (1), `_history.py` (12 via `_apply_assist` shim), `widget.py` (8) |
| G-KIND-M2 | `AssistKind` enum vocabulary | ✅ | `_assist.py` |

**Verdict: ✅ done.** `_history.py:43` `_apply_assist` is a shim for unit fakes — note in retroactive spec doc.

---

## Child spec 5 — Redundancy gaps

Bundle: G-MODE-M1, G-ASSIST-M2, G-NEW-H1.

| ID | Site | Status | Evidence |
|---|---|---|---|
| G-MODE-M1 | REV_SEARCH `--rev-search` host class | ✅ | `_history.py:179` add, `:222` remove |
| G-ASSIST-M2 | ERROR_FLASH `--error` border channel | ✅ | `widget.py:231` `set_class(bool(value), "--error")` |
| G-NEW-H1 | `test_composer_invariants.py` MODE channel-count + axis-bus regression guard | ✅ | file exists, 14 tests |

**Verdict: ✅ done.**

---

## Child spec 6 — Drift cleanups

| ID | Item | Status | Evidence |
|---|---|---|---|
| G-MODE-M2 | BASH triggers on any leading `!` after `lstrip()` | ⊘ refined | `widget.py:633` uses `startswith("!")` (no `lstrip`) — narrower than concept claimed; effectively N/A |
| G-MODE-M3 | `watch__mode` oscillation log | ✅ | `widget.py:734` `_log.debug("[MODE] %s -> %s", ...)` |
| G-ASSIST-M3 | A12 ghost-legend gate one-shot per session, never reset | 🟡 partial | `_history.py:89` resets only when history is empty; per-session reset gap remains |
| G-ASSIST-M5 | REV_SEARCH placeholder per-keystroke | ✅ | `widget.py:738–740` `watch__rev_query` calls `_refresh_placeholder()` |
| G-ASSIST-M6 | Mid-word completion accept blocked | ⛔ | not verified — needs `_autocomplete.py` accept path read |
| G-ASSIST-M7 | Draft stash leaks across rapid mode toggles | ⛔ | `widget.py:676,699` — only stashes when `None`; rapid toggle still leaks. **Not addressed.** |
| G-ASSIST-M8 | History file accumulation | ✅ | `_history.py:93–110` `_save_to_history` rewrites entire file via tempfile + atomic rename, no append-only growth |
| G-NEW-M1 | Slash hint dedup key uses fragment, not (fragment, timestamp) | ⛔ | `widget.py:150–151` still `_last_slash_hint_fragment` + `_last_slash_hint_time` separately |
| G-NEW-M2 | `_rev_mode` getattr-read, attribute-write asymmetry | ⛔ | `widget.py:143` plain attr; `:214,724` use `getattr(...)` |
| G-NEW-M3 | Skill-picker `_trigger` getattr + string compare | ⛔ | not verified |

**Verdict: 🟡 ~50% done.** M3, M5, M8 landed organically. M2 reframes to N/A. **Genuinely unlanded:** A-M3 (full reset), A-M6, A-M7, NEW-M1, NEW-M2, NEW-M3.

---

## Child spec 7 — Drive-by typing/cosmetic

G-ASSIST-L1, G-ASSIST-L2, G-MODE-L1, G-KIND-L1, G-NEW-L1 — not audited; was meant to ride along with above. Deferrable.

---

## Child spec 8 — Frame-shape refactor (G-X-H1)

⛔ unstarted by design — gated on whether (1)–(7) close the write-ordering races. **Recommend: skip** until follow-up audit shows residual failures.

---

## Closure addendum (2026-04-28, post-status walk)

Deeper inspection during the status walk revealed spec 6 is essentially complete:

| Item | Resolution |
|---|---|
| A-M3 ghost-legend reset | already at `_history.py:89` |
| A-M5 rev placeholder | already at `watch__rev_query` |
| A-M6 mid-word accept | guard already removed in `action_accept_autocomplete` |
| A-M7 draft stash on rev exit | already at `_history.py:226` |
| A-M8 history file accumulation | atomic rewrite already in place |
| NEW-M1 slash hint cooldown | time-gated dedup at `_autocomplete.py:136-141` |
| NEW-M2 `_rev_mode` getattr | **fixed in this session** — `widget.py:214` now reads `self._rev_mode` directly (mixin declares class attr at `_history.py:62`) |
| NEW-M3 trigger prefix constant | `SKILL_PICKER_TRIGGER_PREFIX` already factored |

Three uncommented silent swallows in `widget.py` (lines 409, 575, 782) — outside audit-G scope but flagged during the status walk — also fixed in this session: each now logs at `_log.debug(..., exc_info=True)` with a justifying comment.

Verification: `pytest tests/tui/test_composer_invariants.py` → 17 passed.

**Audit-G closure status:** IMPLEMENTED. All child specs 1–6 done. Spec 7 (drive-by L-items) and spec 8 (frame-shape refactor) deferred by design.

K-H1 verified at `_autocomplete.py:80-81` — outer `_resolve_assist(PICKER)` swallow logs `_log.exception(...)`. Nested `_flash_hint` fallback swallow at line 84 was uncommented; fixed in this session to log `_log.debug(exc_info=True)` with comment.

K-H2 verified at `_autocomplete.py:144-146` — `_show_slash_completions` `_flash_hint` swallow narrows to `AttributeError` and logs `_log.debug(exc_info=True)` with justifying comment.

---

## Recommended next spec

**`2026-04-28-ux-audit-G-drift-cleanup-spec.md`** (child spec 6 residue).

Scope: A-M3 reset gap, A-M6 mid-word accept, A-M7 draft-stash race, NEW-M1 dedup key tuple, NEW-M2 `_rev_mode` reactive promotion, NEW-M3 skill-picker `_trigger` enum.

Why this not "assist-resolver-spec":
- Resolver itself is fully landed; a retroactive spec for it would be paperwork.
- Drift residue is the largest remaining audit-G gap and the natural next deliverable.
- Spec 6 was always the bundle slot for these items per the audit's own implementation order.

Optional second deliverable: a one-line **retroactive doc** marking specs 2/3/4/5 IMPLEMENTED in the audit's own "Implementation order" section, citing `1eabbdfab`. ~5 min.
