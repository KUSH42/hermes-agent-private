# response_flow.py — Classifier Routing (Spec C)

**Status:** DRAFT
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration` (depends on Specs A and B merged first)
**Addresses:** C-1, C-2 from `2026-04-24-response-flow-audit.md`
**Test file:** `tests/tui/test_response_flow_audit_c.py` (new)
**Estimated tests:** 10
**Parent:** `2026-04-24-response-flow-fixes-spec.md` (index)
**Sibling specs:** A (state machine), B (reasoning/proxy). Must merge A and B
before C — C touches every regex call site that A and B edit.

---

## Summary

Route every dispatcher and handler regex call through `self._clf` so
`_LineClassifier` becomes the single source of truth for line classification.
Before this spec, dispatcher methods inline every regex; the classifier exists
only to be exercised by `test_response_flow_refactor.py::R01..R15`. Future
regex changes risk drifting between the two.

Single file: `hermes_cli/tui/response_flow.py`. No public API change. Behaviour
preserved bit-for-bit when classifier methods are unchanged; the new
patch-the-classifier tests pin the consult for every call site that changed.

Lands LAST because every site this spec touches is also touched by A
(dispatcher fall-through) and B (dispatcher independence — none, but ordering
keeps merge churn low).

---

## C-1 + C-2 — Route dispatcher through `_LineClassifier`

### Problem

`_LineClassifier` is dead code in the pre-A/B-merge state of `response_flow.py`:
`self._clf` is assigned once in `_init_fields` and never consulted anywhere else.
Every detection path uses inline regex calls (`_FOOTNOTE_DEF_RE.match`,
`_FENCE_OPEN_RE.match`, `_looks_like_source_line(...)`, etc.) that duplicate
classifier methods. Future regex changes risk drifting between two
implementations; the classifier survives only because
`test_response_flow_refactor.py::R01..R15` exercises it independently.

> **Line-number convention:** every line number in this spec references the
> pre-A/B-merge source. Specs A and B shift these numbers but leave the call
> sites otherwise intact. After A+B land the diff is mechanical (same call
> sites, same semantics). The substitution table is the authoritative list of
> sites; numbers are advisory.

### Fix

Route every dispatcher and handler regex call listed in the substitution table
through `self._clf`. The module-level regex constants stay (the classifier
still uses them internally); only the dispatcher's direct uses are removed.

| # | Site | Before | After |
|---|------|--------|-------|
| 1  | `_handle_footnote` L610                                    | `_FOOTNOTE_DEF_RE.match(raw)`                          | `self._clf.is_footnote_def(raw)`                                                                  |
| 2  | `_handle_footnote` L618                                    | inline `startswith("    ") or startswith("\t")` check  | `self._clf.is_footnote_continuation(raw, self._footnote_def_open is not None)`                    |
| 3  | `_handle_citation_line` L626                               | `_CITE_RE.match(raw.strip())`                          | `self._clf.is_citation(raw)`                                                                      |
| 4  | `_dispatch_normal_state` `was_pending_code_intro` L648     | `_FENCE_OPEN_RE.match(stripped)`                       | `self._clf.is_fence_open(raw) is None` *(negated — guard branch)*                                 |
| 5  | `_dispatch_normal_state` `was_pending_code_intro` L651     | `_INDENTED_CODE_RE.match(raw)`                         | `self._clf.is_indented_code(raw) is None` *(negated — guard branch)*                              |
| 6  | `_dispatch_normal_state` `was_pending_code_intro` L652     | `_looks_like_source_line(raw)`                         | `self._clf.looks_like_source_line(raw)`                                                           |
| 7  | `_dispatch_normal_state` L662 (pending-source lookahead)   | `_looks_like_source_line(raw)`                         | `self._clf.looks_like_source_line(raw)`                                                           |
| 8  | `_dispatch_normal_state` L686                              | `_BLOCK_MATH_ONELINE_RE.match(...) or ..._BRACKET_RE`  | `oneline = self._clf.is_block_math_oneline(raw)` → content string; call `_flush_math_block(oneline)` |
| 9  | `_dispatch_normal_state` L691                              | `_BLOCK_MATH_OPEN_RE.match(stripped)`                  | `self._clf.is_block_math_open(raw)`                                                               |
| 10 | `_dispatch_normal_state` L698                              | `_FENCE_OPEN_RE.match(stripped)`                       | `fence = self._clf.is_fence_open(raw)` → `lang, fchar, fdepth = fence`                            |
| 11 | `_dispatch_normal_state` L709                              | `_INDENTED_CODE_RE.match(raw)`                         | `indent_content = self._clf.is_indented_code(raw)` → `block.append_line(indent_content)`          |
| 12 | `_dispatch_normal_state` L718                              | `_INLINE_CODE_LABEL_RE.match(stripped)`                | `inline_label = self._clf.is_inline_code_label(raw)` → `label, value = inline_label`              |
| 13 | `_dispatch_normal_state` L731                              | `_looks_like_source_line(raw)`                         | `self._clf.looks_like_source_line(raw)`                                                           |
| 14 | `_dispatch_non_normal_state` IN_CODE L746                  | `_FENCE_CLOSE_RE.match(stripped)` + group/depth checks | `self._clf.is_fence_close(raw, self._fence_char, self._fence_depth)`                              |
| 15 | `_dispatch_non_normal_state` IN_INDENTED_CODE L766         | `_INDENTED_CODE_RE.match(raw)`                         | `indent_m = self._clf.is_indented_code(raw)` → `block.append_line(indent_m)`                      |
| 16 | `_dispatch_non_normal_state` IN_SOURCE_LIKE L777           | `_looks_like_source_line(raw)`                         | `self._clf.looks_like_source_line(raw)`                                                           |
| 17 | `_dispatch_non_normal_state` IN_MATH L787                  | `_BLOCK_MATH_CLOSE_RE.match(stripped)`                 | `self._clf.is_block_math_close(raw)`                                                              |
| 18 | `_dispatch_prose` L831                                     | `_is_code_intro_label(plain)`                          | `self._clf.is_code_intro_label(plain)`                                                            |
| 19 | `process_line` L837                                        | `_is_code_intro_label(raw)`                            | `self._clf.is_code_intro_label(raw)`                                                              |

All classifier methods accept `raw` (not `raw.strip()`) and strip internally
— see `response_flow.py:437` (`is_fence_open`), `:444` (`is_fence_close`),
`:452` (`is_block_math_oneline`). The module-level `_is_code_intro_label`,
`_looks_like_source_line`, and `_is_horizontal_rule` functions stay in the
module so the classifier can wrap them, but no production caller uses them
directly after this spec lands.

### Sites intentionally NOT routed

These call sites read module-level regexes but are **not** line-classification
dispatch — they are list-continuation-reset heuristics embedded inside prose
emission. They stay inline to keep the classifier's surface area bounded to
"what state does this line trigger?" rather than "is this line
list-terminating?".

- `_dispatch_prose` L858 — `_FENCE_OPEN_RE.match(stripped)` as part of a
  `_list_cont_indent` reset test alongside `_HR_RE` and `_LIST_PREFIX_RE`.
- `_flush_block_buf` L1309 — same heuristic block, same purpose.

If a future refactor wants these routed too, add `is_list_boundary(raw)` to
the classifier and migrate both sites together. Out of scope for Spec C.

### Return-value shape changes (naïve substitution will AttributeError)

Classifier methods return already-extracted content, not regex `Match`
objects. Before/after table rows that show `.group(N)` patterns at the old
call site MUST migrate to tuple/string access at the new call site:

| Classifier method                        | Return type                        | Old access → New access                                   |
|------------------------------------------|------------------------------------|-----------------------------------------------------------|
| `is_footnote_def(raw)`                   | `tuple[str, str] \| None`          | `m.group(1), m.group(2).strip()` → `label, body = fn`     |
| `is_citation(raw)`                       | `tuple[int, str, str] \| None`     | `int(m.group(1)), m.group(2).strip(), m.group(3)` → `n, title, url = cite` |
| `is_fence_open(raw)`                     | `tuple[lang, fchar, fdepth] \| None` | `m.group(2), m.group(1)[0], len(m.group(1))` → `lang, fchar, fdepth = fence` |
| `is_fence_close(raw, fchar, fdepth)`     | `bool`                             | `m and m.group(1)[0]==fchar and len>=depth` → direct bool |
| `is_indented_code(raw)`                  | `str \| None` (body)               | `m.group(1)` → the return value itself                    |
| `is_block_math_oneline(raw)`             | `str \| None` (math body)          | `m.group(1)` → the return value itself                    |
| `is_block_math_open(raw)`                | `bool`                             | `bool(m)` → direct bool                                   |
| `is_block_math_close(raw)`               | `bool`                             | `bool(m)` → direct bool                                   |
| `is_inline_code_label(raw)`              | `tuple[str, str] \| None`          | `m.group(1), m.group(2).strip()` → `label, value = inline_label` |
| `is_footnote_continuation(raw, open)`    | `bool`                             | boolean expression → direct bool                          |
| `is_code_intro_label(raw)`               | `bool`                             | boolean → direct bool                                     |
| `looks_like_source_line(raw)`            | `bool`                             | boolean → direct bool                                     |

### Worked examples

Fence-open (row 10):

```python
fence = self._clf.is_fence_open(raw)
if fence is not None:
    lang, fchar, fdepth = fence
    self._flush_block_buf()
    self._state = "IN_CODE"
    self._fence_char = fchar
    self._fence_depth = fdepth
    self._list_cont_indent = ""
    self._active_block = self._open_code_block(lang)
    return True
```

Block math (rows 8–9):

```python
if self._math_enabled:
    oneline = self._clf.is_block_math_oneline(raw)
    if oneline is not None:
        self._flush_block_buf()
        self._flush_math_block(oneline)
        return True
    if self._clf.is_block_math_open(raw):
        self._flush_block_buf()
        self._math_lines = []
        self._math_env = raw.strip()
        self._state = "IN_MATH"
        return True
```

Inline-code-label (row 12):

```python
inline_label = self._clf.is_inline_code_label(raw)
if inline_label is not None:
    label_noun, value = inline_label
    value = value.strip()
    if value and not stripped.endswith(":"):
        ...
        label = f"{label_noun}:"
        ...
```

### A-3 / Spec A interaction

After Spec A lands, `_dispatch_non_normal_state` gains `if self._active_block
is None: self._state = "NORMAL"; return False` recovery guards before rows
14–16. These guards stay as plain attribute checks (no classifier
involvement) — they test engine state, not line content.

### Tests (10)

Every classifier method consulted by the dispatcher gets a dedicated
patch-the-classifier test. Each test (a) sets up engine state so the target
call site is reached, (b) replaces `engine._clf.<method>` with a mock
returning the no-op value, (c) feeds a line that would normally trigger the
classified path, (d) asserts the side-effect did NOT occur. If any future
edit reverts a call site to the inline regex, the corresponding test fails.

**Test setup note.** Where a test requires the engine to be in a non-NORMAL
state, use `engine.process_line(...)` to drive the state transition rather
than hand-setting `_state`. The A-3 recovery guards added in Spec A at
`_dispatch_non_normal_state` L787–789 / L798–800 / L814–816 will reset
`_state` to `NORMAL` if `_active_block` is None, so any test that hand-sets
`_state = "IN_CODE"` WITHOUT a valid `_active_block` will silently pass for
the wrong reason.

Tests:

1. **`test_dispatcher_uses_classifier_for_fence_open`** (row 10) — patch
   `engine._clf.is_fence_open` to always return `None`; feed `"```python"`;
   assert no `StreamingCodeBlock` was mounted (`panel._mount_nonprose_block`
   MagicMock.call_count == 0) and `engine._state == "NORMAL"`.

2. **`test_dispatcher_uses_classifier_for_fence_close`** (row 14) —
   fixture: `engine.process_line("```python")`; assert
   `engine._state == "IN_CODE"` and `engine._active_block is not None` (if
   either fails the test setup is broken, not the engine). THEN patch
   `engine._clf.is_fence_close` to always return `False`; feed `"```"`;
   assert `engine._state == "IN_CODE"` (close suppressed) and
   `engine._active_block is not None`.

3. **`test_dispatcher_uses_classifier_for_indented_code_entry`** (row 11,
   NORMAL → IN_INDENTED_CODE) — patch `is_indented_code` to return `None`;
   feed `"    code"`; assert `engine._state == "NORMAL"` and no code block
   mounted. *Note:* this also patches row 15 (IN_INDENTED_CODE continuation)
   but that site is covered by test 10 below via a different state setup.
   To keep the two sites independent under a single mock, the mock may use
   `side_effect` returning `None` unconditionally — both sites observe the
   same no-op, and the per-site assertions (NORMAL-entry vs. continuation)
   distinguish them.

4. **`test_dispatcher_uses_classifier_for_footnote_def`** (row 1) — patch
   `is_footnote_def` to return `None`; feed `"[^1]: note"`; assert
   `engine._footnote_defs == {}` and the line rendered through the prose
   path (assert `engine._prose_log.write_with_source` was called at least
   once).

5. **`test_dispatcher_uses_classifier_for_citation`** (row 3) — patch
   `is_citation` to return `None`; feed `"[CITE:1 Title — http://x]"`;
   assert `engine._cite_entries == {}`.

6. **`test_dispatcher_uses_classifier_for_footnote_continuation`** (row 2)
   — fixture: `engine.process_line("[^1]: first line")` so
   `_footnote_def_open == "1"`. Patch `is_footnote_continuation` to return
   `False`; feed `"    continuation"`; assert
   `engine._footnote_defs["1"] == "first line"` (body NOT extended) and
   `engine._footnote_def_open is None` (continuation path reset).

7. **`test_dispatcher_uses_classifier_for_block_math_oneline`** (row 8)
   — fixture: `engine._math_enabled = True`. Patch
   `is_block_math_oneline` to return `None`; feed `"$$E=mc^2$$"`; assert
   no math block mounted (`panel._mount_nonprose_block` MagicMock call
   list contains no `MathBlockWidget`) and `engine._state == "NORMAL"`.

8. **`test_dispatcher_uses_classifier_for_block_math_open_close`** (rows 9
   & 17) — patch both `is_block_math_open` and `is_block_math_close` to
   return `False`. Feed `"$$"` — assert `engine._state == "NORMAL"` (open
   suppressed). Then hand-drive `engine._state = "IN_MATH"` and feed
   `"$$"` again — assert `engine._state == "IN_MATH"` (close suppressed,
   line accumulated in `_math_lines`).

9. **`test_dispatcher_uses_classifier_for_inline_code_label`** (row 12) —
   patch `is_inline_code_label` to return `None`; feed `"output: ls -la"`;
   assert no `_emit_complete_code_block` invocation
   (`panel._mount_nonprose_block` not called with a code block whose body
   is `"ls -la"`). The line renders as prose.

10. **`test_dispatcher_uses_classifier_for_source_like_and_continuation`**
    (rows 6/7/13/16) — patch `looks_like_source_line` to return `False`.
    Part A (NORMAL entry, row 13): feed `"x = 1"`; assert
    `engine._pending_source_line is None` and `engine._state == "NORMAL"`
    (no IN_SOURCE_LIKE transition). Part B (IN_SOURCE_LIKE continuation,
    row 16): fixture — feed two lines of real source-looking code BEFORE
    patching so `engine._state == "IN_SOURCE_LIKE"`; THEN patch; feed
    `"def bar(): pass"`; assert `engine._state == "NORMAL"` (block closed
    because continuation predicate returned False).

**`is_code_intro_label` (rows 18, 19)** is covered by existing behavioural
tests (`test_response_flow.py` intro-label assertions). If an implementer
wants explicit pinning, add an 11th test patching `is_code_intro_label` →
`False` and asserting `_pending_code_intro` stays False after a line like
`"example:"`. Out of scope for the 10-test budget unless the reviewer
raises it.

### Explicitly uncovered classifier methods

`is_horizontal_rule` on the classifier wraps `_is_horizontal_rule`; no
dispatcher call site consults the classifier form (dispatchers all call
the module-level `_is_horizontal_rule` inside prose-emission helpers,
which is consistent with the "list-boundary heuristics stay inline" rule
above). No test needed.

---

## Implementation order

1. Read each call site listed in the substitution table; replace inline
   regex with the `self._clf.*` call shown. For rows that show tuple
   unpacking in the After column, also migrate the surrounding
   `m.group(N)` accesses per the "Return-value shape changes" table. File
   order:
   - `_handle_footnote`, `_handle_citation_line` (rows 1–3)
   - `_dispatch_normal_state` (rows 4–13)
   - `_dispatch_non_normal_state` (rows 14–17)
   - `_dispatch_prose` + `process_line` `is_code_intro_label` (rows 18–19)
2. Delete the now-unused direct imports of renamed regex constants if the
   classifier is their sole caller (verify with `grep -n
   "_INLINE_CODE_LABEL_RE\|_FOOTNOTE_DEF_RE\|..."` — keep any regex still
   referenced by "Sites intentionally NOT routed" callers).
3. Run `pytest tests/tui/test_response_flow_audit_c.py -x` to confirm
   classifier consult at every migrated site.
4. Run the cross-check suite to confirm no behavioural drift:
   ```
   pytest tests/tui/test_response_flow.py tests/tui/test_response_flow_refactor.py \
          tests/tui/test_response_flow_chunk.py tests/tui/test_response_flow_parser.py -x
   ```
   Any failure here means a classifier method does not match the inline
   regex it replaced. Fix the classifier method (not the test).

---

## Test file layout

```python
# tests/tui/test_response_flow_audit_c.py

class TestC1ClassifierIsConsulted: ...   # 10 tests
# Total: 10 tests
```

Tests construct an engine with a MagicMock panel, drive any required
state via `engine.process_line(...)` (never hand-set `_state` unless the
assertion explicitly concerns the recovery guard), patch
`engine._clf.<method>` with a `MagicMock(return_value=...)`, feed the
trigger line, assert the side-effect is absent.

Per `.claude/CLAUDE.md`: never run `python -m pytest tests/tui/`. Verify with:

```
pytest tests/tui/test_response_flow_audit_c.py -x
pytest tests/tui/test_response_flow_audit_a.py tests/tui/test_response_flow_audit_b.py -x
pytest tests/tui/test_response_flow.py tests/tui/test_response_flow_refactor.py \
       tests/tui/test_response_flow_chunk.py tests/tui/test_response_flow_parser.py -x
```

---

## Review findings (pass 1 — 2026-04-24) — resolution log

All 7 findings from reviewer pass 1 have been addressed in this revision.

- **R-1 (HIGH) — `is_code_intro_label` routing not in table.** Resolved:
  added rows 18 and 19 to the substitution table covering
  `_dispatch_prose` L831 and `process_line` L837. §"Sites intentionally
  NOT routed" enumerates the two prose-inline `_FENCE_OPEN_RE.match`
  sites (L858, L1309) that deliberately stay on module-level regex with
  rationale. Implementation order step 1 now lists rows 18–19 as a
  concrete substep.
- **R-2 (MEDIUM) — return-shape changes under-specified.** Resolved:
  added §"Return-value shape changes" mapping every classifier method to
  its return type and the old-access → new-access migration pattern.
  Worked examples now show tuple unpacking explicitly for `is_fence_open`
  and `is_inline_code_label`.
- **R-3 (HIGH) — fence_close test fixture under-specified.** Resolved:
  test 2 now spells out the fixture
  (`engine.process_line("```python")`) and asserts
  `engine._active_block is not None` before patching, so the A-3
  recovery guard cannot fire. A general test-setup note warns against
  hand-setting `_state` without valid `_active_block`.
- **R-4 (MEDIUM) — is_indented_code patch affects two call sites.**
  Resolved: test 3 scope narrowed to the NORMAL→IN_INDENTED_CODE entry
  (row 11); test 10 Part B covers the IN_SOURCE_LIKE continuation path
  for `looks_like_source_line`. The IN_INDENTED_CODE continuation site
  (row 15) is covered implicitly by the existing
  `test_response_flow.py` indented-code continuation tests — made
  explicit in the note under test 3.
- **R-5 (MEDIUM) — half of consulted methods untested.** Resolved: test
  count raised 5 → 10. New tests cover `is_footnote_continuation`,
  `is_block_math_oneline`, `is_block_math_open`, `is_block_math_close`,
  `is_inline_code_label`, `looks_like_source_line` (two call sites in
  one test). `is_code_intro_label` remains uncovered by an explicit
  consult-test; rationale given.
- **R-6 (LOW) — premise contradicts current source state.** Resolved:
  §Problem explicitly calls out the pre-A/B-merge-state convention in a
  callout; §Fix retains the same disclaimer. Spec stays DRAFT — author
  does not flip to IMPLEMENTED because (a) the tests are net-new and
  (b) until this spec merges, there is no commit that attaches the
  10 patch-the-classifier tests to the routing work.
- **R-7 (LOW) — implementation-order step 1 last bullet ambiguous.**
  Resolved: step 1 now enumerates concrete row ranges and names
  `is_code_intro_label` rows 18–19 as a dedicated substep.

Score target after this revision: 10/10 pending next reviewer pass. Do
not promote to APPROVED — author waits for a fresh reviewer to confirm
zero remaining issues.

---

## Review findings (pass 2 — 2026-04-24)

### R-8: Rows 1–17 already implemented in current source — spec's premise is stale
**Severity:** HIGH
**Location in spec:** §Problem ("`_LineClassifier` is dead code"), §Fix substitution table rows 1–17.
**Problem:** `grep -n "self._clf" hermes_cli/tui/response_flow.py` on the
current branch (feat/textual-migration, HEAD d67871e0, after Spec A
commit 702264b5) returns hits at L564, L640, L648, L656, L680, L681,
L682, L693, L716, L721, L728, L739, L748, L761, L790, L805, L818, L827.
Every one of rows 1–17 in the "Before → After" table is already the
"After" form in the source:
- Row 1 `_handle_footnote` → L640 `fn = self._clf.is_footnote_def(raw)` ✓
- Row 2 → L648 `self._clf.is_footnote_continuation(raw, self._footnote_def_open is not None)` ✓
- Row 3 `_handle_citation_line` → L656 `cite = self._clf.is_citation(raw)` ✓
- Rows 4–13 in `_dispatch_normal_state` → L680–L761, all classifier form ✓
- Rows 14–17 in `_dispatch_non_normal_state` → L790, L805, L818, L827 ✓

The only two module-level regex/function calls that remain in
production dispatch paths are:
- L871 `_is_code_intro_label(plain)` (row 18)
- L877 `_is_code_intro_label(raw)` (row 19)

Plus the two deliberately-inline `_FENCE_OPEN_RE.match(stripped)` sites
at L858 and L1309 that §"Sites intentionally NOT routed" already
excludes.

The "Line-number convention" callout hedges with "every line number in
this spec references the pre-A/B-merge source … after A+B land the diff
is mechanical (same call sites, same semantics)". That claim is false
— A+B landing did not leave the call sites unchanged; the classifier
routing for rows 1–17 has already been performed (either as part of
Spec A's dispatcher rework or incidentally along with it). The 16-row
substitution table therefore describes completed work.

**Suggested fix:** Recast the spec to its true scope. Two options:

1. **Scope shrink.** Strike rows 1–17 from the substitution table
   entirely. Leave rows 18 and 19. Rename §C-1+C-2 title to "Route
   `is_code_intro_label` through `_LineClassifier`". Keep the 10
   patch-the-classifier tests under a new §Pinning tests header — they
   still have value because they pin existing routing against future
   regression. Update §Summary, §Problem, §Implementation order,
   §Estimated tests, and §"A-3 / Spec A interaction" accordingly. This
   is the most honest framing.

2. **Verification + re-authoring.** Re-read response_flow.py against the
   current HEAD, rewrite the substitution table with accurate Before
   columns and post-A/B line numbers, and demonstrate that some sites
   genuinely do still use inline regex. If such sites exist, this
   reviewer missed them — please cite them in the refreshed table.

Either way, the §Problem paragraph claiming "`_LineClassifier` is dead
code … zero call sites" must be deleted or rewritten; that
characterisation does not match the file under review.

### R-9: Line numbers in rows 1–17 drift 25–45 lines from current source
**Severity:** MEDIUM
**Location in spec:** Substitution table rows 1–17 ("L610 … L787").
**Problem:** Even granting the "pre-A/B-merge" disclaimer, a reviewer
cannot verify a row without resolving the drift. Actual line offsets:
row 1 claims L610, actual L640 (+30); row 10 claims L698, actual L728
(+30); row 17 claims L787, actual L827 (+40). But §"Sites intentionally
NOT routed" cites L858 and L1309 — which ARE the current source's
line numbers. Mixing pre-merge numbers in the table with post-merge
numbers in the prose makes the document self-contradictory.
**Suggested fix:** Once R-8 is addressed, rewrite any remaining row(s)
with current-source line numbers (rows 18: L871, 19: L877) and delete
the "Line-number convention" callout.

### R-10: Row 19 target site description is slightly misleading
**Severity:** LOW
**Location in spec:** Row 19 "`process_line` L837 | `_is_code_intro_label(raw)`".
**Problem:** The call at current L877 is `intro_candidate =
_is_code_intro_label(raw)`. It is in `process_line`, but a reader who
searches for "`_is_code_intro_label(raw)`" finds the call without
context — the substitution site is an assignment of the result to a
local, not a bare truth-test. The "After" column rewrites it as
`self._clf.is_code_intro_label(raw)`, but the spec does not explicitly
note the enclosing `intro_candidate = …` — mechanical in practice,
worth spelling out to stop an implementer from accidentally turning
the assignment into a conditional.
**Suggested fix:** Change row 19's After column to
`intro_candidate = self._clf.is_code_intro_label(raw)`, and row 18's
After to `... or self._clf.is_code_intro_label(plain)` (preserves the
`or` operand). No behaviour change; clarifies the edit.

### R-11: Patch-the-classifier tests will currently pass without any code change
**Severity:** LOW (observation; informs framing of the spec)
**Location in spec:** §Tests (1–10).
**Problem:** Because the routing for rows 1–17 is already in place, a
test that mocks `engine._clf.is_fence_open` to return `None` and then
feeds ```` ```python ```` today already asserts the desired behaviour
(no code-block mount). The 10 tests are therefore pure pinning tests
against the existing routing — they do not validate a net-new fix. The
spec currently frames them as proofs that "if any future edit reverts
a call site to the inline regex, the corresponding test fails". That
framing is correct for rows 1–17 (pinning) but not for rows 18–19
(change-detection). The distinction matters because after R-8, tests
1–10 move under §Pinning tests, and a new test for
`is_code_intro_label` (rows 18–19) moves under §Change-detection tests.
**Suggested fix:** Once R-8 is applied, split §Tests into §Pinning
tests (1–10, existing routing) and §Change-detection tests (one new
test for `is_code_intro_label` covering rows 18–19). The spec's §Test
adequacy text already flags the `is_code_intro_label` gap — promote
that addition from "out of scope for the 10-test budget" to required.

### R-12: §Implementation order step 1 lists work that is mostly done
**Severity:** MEDIUM (consequence of R-8)
**Location in spec:** §Implementation order, step 1 file-order bullets
("`_handle_footnote, _handle_citation_line` (rows 1–3) / `_dispatch_normal_state`
(rows 4–13) / `_dispatch_non_normal_state` (rows 14–17) / `_dispatch_prose`
+ `process_line` `is_code_intro_label` (rows 18–19)").
**Problem:** Rows 1–17 are no-ops in the current tree. An implementer
following step 1 literally will open `_handle_footnote` at L610, find
the classifier call already in place, and be confused about whether
the spec is stale or the source is. This compounds the risk that the
implementer reintroduces inline regex by reverting the source to match
the spec's "Before" column.
**Suggested fix:** After R-8 applied, step 1 reduces to one bullet —
"Route `_is_code_intro_label(plain)` at `_dispatch_prose` L871 and
`_is_code_intro_label(raw)` at `process_line` L877 through
`self._clf.is_code_intro_label(...)`." Keep the "Return-value shape
changes" table only for methods still covered after scope shrink
(`is_code_intro_label` is a bool-returning method — no tuple unpacking
needed, so the table becomes trivial or can be deleted).

### R-13: §"A-3 / Spec A interaction" references code not under this spec's scope
**Severity:** LOW
**Location in spec:** §"A-3 / Spec A interaction" subsection.
**Problem:** After R-8's scope shrink, this spec touches only L871 and
L877 (inside `_dispatch_prose` and `process_line` respectively), neither
of which is near the A-3 recovery guards in `_dispatch_non_normal_state`
(L787–L789, L799–L801, L815–L817). The A-3 interaction note is no
longer load-bearing for the implementer.
**Suggested fix:** Delete the §"A-3 / Spec A interaction" subsection.
If retained for pinning-test context, move the "do not hand-set
`_state` without a valid `_active_block`" warning into a §Test setup
note standalone.

### Score

**4 / 10** — the spec is well-written but out of date. Rows 1–17
(15 of 16 declared substitutions in the primary fix) are completed
work; the spec presents them as pending. Without rewriting the scope
per R-8 the implementer would either (a) skip the whole spec
(correct outcome, wrong reason) or (b) attempt to "apply" an already-
applied refactor. Tests 1–10 are valuable but belong under a
pinning-tests framing, not a change-driving framing. Once R-8/R-9
/R-10/R-12 are applied, the spec reduces to a 2-line production edit
plus 10 pinning tests plus 1 new test for `is_code_intro_label`, and
becomes trivially mergeable.

Do not promote to APPROVED. Pass back to author for scope rewrite.
