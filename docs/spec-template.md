# [Area] — [Name] Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** YYYY-MM-DD
**Branch base:** `feat/textual-migration`
**Addresses:** [Issue IDs or feature refs]
**Test file:** `tests/tui/test_slug.py`
**Estimated tests:** N

---

## Summary

One paragraph: what this spec does and why. No implementation details here.

---

## [ISSUE-ID] — [Short title]

### Problem

What is broken or missing. Include file path and line numbers where relevant.

```python
# current code showing the issue
```

### Fix

Exact change required. Diff-style or prose + snippet. Include all edge cases.

```python
# replacement code
```

### Behavior table (if applicable)

| Input | Condition | Expected |
|-------|-----------|----------|
| ...   | ...       | ...      |

### Acceptance criteria

One entry per criterion. Each entry states all five:

- Precondition and concrete input or fixture.
- Action through the real entry point (not a private helper).
- Observable result, including state and side effects.
- Failure condition or a measurable pass threshold.
- Verification: method, environment, evidence location.

If the criterion depends on ANSI ordering, resize signals, focus escapes, or
scrollback, Pilot (`run_test`) cannot prove it. Name a real PTY check (tmux
where available) and record terminal type, size, and OS. Otherwise mark the
criterion unverified.

### Tests (N)

- `test_name` — what it asserts, and why the behavior matters
- `test_name` — what it asserts, and why the behavior matters

---

## [ISSUE-ID] — [Short title]

<!-- repeat section for each issue -->

---

## Implementation order

1. [ISSUE-ID] first — reason
2. [ISSUE-ID] second — reason

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. `Acceptance` stays `unverified` until evidence exists; do not
infer it from `IMPLEMENTED`.

---

## Test file layout

```python
# tests/tui/test_slug.py

class TestIssueA: ...   # N tests
class TestIssueB: ...   # N tests
# Total: N tests
```

All tests use `_FakeInput` / `types.SimpleNamespace` / targeted mocks. No full app
runs unless the widget requires a mounted DOM.
