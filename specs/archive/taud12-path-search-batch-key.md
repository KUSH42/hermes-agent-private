# TAUD-12 — PathSearch Batch-Key Collision Spec

**Status:** APPROVED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** COMP-6, COMP-15, COMP-20
**Test file:** `tests/tui/test_path_search_token.py`
**Estimated tests:** 6

---

## Summary

`_PathSearchRequest.batch_key` is the raw fragment string. Three failure modes:
1. Same fragment, different cwd → batches from prior cwd merge into current cwd's results (COMP-6, COMP-15).
2. Same fragment after backspace+retype → in-flight worker from prior trigger appends to "current" `_raw_candidates`.
3. cwd captured at `_fire_path_search` time, not at debounce-schedule time → `/cd` mid-debounce walks new cwd against old fragment intent (COMP-20).

Fix: monotonic token stamped at schedule time, included in `batch_key`, cwd captured at schedule time and threaded into `_fire_path_search`.

---

## Existing code shape (read before implementing)

All changes are in `hermes_cli/tui/input/_path_completion.py`.

Key facts:
- `_PathSearchRequest` is a frozen dataclass with fields: `batch_key: str`, `match_query: str`, `root: Path`, `insert_prefix: str`. There is no `fragment` or `cwd` field; `root` is the resolved base directory.
- Debouncing lives in `_show_path_completions` (not a method called `_schedule_path_completions`).
- `_fire_path_search(self, fragment: str)` is the debounce callback; it calls `_resolve_path_search_request()` to build a `_PathSearchRequest`, then calls `provider.search(request.batch_key, request.root, ...)`.
- `on_path_search_provider_batch` re-calls `_resolve_path_search_request()` on each batch arrival and compares `message.query` against `request.batch_key`. There is no stored `_current_request` field.
- `PathSearchProvider.Batch` (nested message class on `PathSearchProvider`) carries `.query: str`, `.batch: list[PathCandidate]`, `.final: bool`. There is no field named `batch_key` on this message; the correlating field is `.query`.
- `_resolve_path_search_request()` is called from three places: `_fire_path_search`, `on_path_search_provider_batch`, and `_push_to_list`.

---

## Fix

### Step 1 — Add `_path_search_token` to `_PathCompletionMixin` and `HermesInput.__init__`

In `_PathCompletionMixin` (`hermes_cli/tui/input/_path_completion.py`), add a class-level declaration alongside the other declared mixin attributes:

```python
_path_search_token: int = 0  # monotonic; incremented at each debounce-schedule
```

In `HermesInput.__init__` (`hermes_cli/tui/input/widget.py`), add per-instance initialisation immediately after the existing `self._path_debounce_timer` line (around line 198):

```python
self._path_search_token: int = 0
self._current_batch_key: str = ""
```

The class-level annotations are type declarations only; the per-instance assignments in `__init__` are required so that each widget instance has its own independent state (matching the pattern for `_raw_candidates` and `_path_debounce_timer`).

### Step 2 — Capture token and cwd in `_show_path_completions`

In `_show_path_completions(self, fragment: str)`, before the `self.set_timer(...)` call, add:

```python
self._path_search_token += 1
token = self._path_search_token
cwd = self._working_directory()
```

Then change the timer lambda from:

```python
self._path_debounce_timer = self.set_timer(
    0.12, lambda: self._fire_path_search(fragment)
)
```

to:

```python
self._path_debounce_timer = self.set_timer(
    0.12,
    partial(self._fire_path_search, fragment=fragment, token=token, cwd=cwd),
)
```

Add `from functools import partial` at the top of the file if not already present.

### Step 3 — Update `_fire_path_search` signature and stale-token guard

Change the method signature from:

```python
def _fire_path_search(self, fragment: str) -> None:
```

to:

```python
def _fire_path_search(self, fragment: str, token: int, cwd: Path) -> None:
```

At the top of the method body, after `self._path_debounce_timer = None`, add the token stale guard:

```python
if token != self._path_search_token:
    return  # stale; user has moved on
```

The existing fragment-staleness guard below it:

```python
if self._current_trigger.fragment != fragment:
    return
```

is now redundant (a mismatched token already covers this case), but keep it as defence-in-depth — do not delete it.

Then thread `cwd` into `_resolve_path_search_request` by passing it as an argument (see Step 4 below) so the request uses the schedule-time cwd, not the current cwd.

### Step 4 — Update `_resolve_path_search_request` to accept an optional cwd override

Change the signature from:

```python
def _resolve_path_search_request(self) -> _PathSearchRequest:
```

to:

```python
def _resolve_path_search_request(self, *, cwd: Path | None = None) -> _PathSearchRequest:
```

Replace the line `cwd = self._working_directory()` inside the method with:

```python
cwd = cwd if cwd is not None else self._working_directory()
```

In `_fire_path_search`, pass the schedule-time cwd:

```python
request = self._resolve_path_search_request(cwd=cwd)
```

The two other call sites (`on_path_search_provider_batch` and `_push_to_list`) continue to call `_resolve_path_search_request()` with no argument (they use current cwd for display/ranking; they don't walk the filesystem).

### Step 5 — Update `batch_key` to include the token

The token is not available inside `_resolve_path_search_request` (it is only known at `_fire_path_search` call time), so the token-prefixing happens after `_resolve_path_search_request` returns, not inside it. Do not change the `_PathSearchRequest(...)` constructions inside `_resolve_path_search_request`. Instead, in `_fire_path_search`, after the call to `_resolve_path_search_request(cwd=cwd)`, replace the returned request's `batch_key` by constructing a new dataclass instance:

```python
request = _PathSearchRequest(
    batch_key=f"{token}:{request.batch_key}",
    match_query=request.match_query,
    root=request.root,
    insert_prefix=request.insert_prefix,
)
```

Then pass `request.batch_key` to `provider.search(...)` as before.

> **Note:** `_PathSearchRequest` is `frozen=True`, so use a new instance, not in-place mutation.

### Step 6 — Store `_current_batch_key` and filter stale batches in `on_path_search_provider_batch`

`on_path_search_provider_batch` re-calls `_resolve_path_search_request()` without a token argument, so the returned `request.batch_key` is the raw fragment without a token prefix. This means the existing comparison `message.query != request.batch_key` will never match a token-prefixed `message.query`. The fix is to store the active token-prefixed key as a field.

**In `_PathCompletionMixin`**, add a class-level declaration:

```python
_current_batch_key: str = ""  # token-prefixed key of the last dispatched search
```

**In `HermesInput.__init__`** (`widget.py`), add per-instance initialisation alongside the other fields (Step 1 location):

```python
self._current_batch_key: str = ""
```

**In `_fire_path_search`**, after constructing the token-prefixed `request`, add:

```python
self._current_batch_key = request.batch_key
```

**In `on_path_search_provider_batch`**, replace the existing guard:

```python
if message.query != request.batch_key:
    return
```

with:

```python
if message.query != self._current_batch_key:
    return
```

The `request` reconstruction call (`_resolve_path_search_request()`) in `on_path_search_provider_batch` is still needed for `request.match_query` used in fuzzy ranking — keep it, but drop the old `batch_key` comparison. Delete the line `request = self._resolve_path_search_request()` only if it is no longer used elsewhere in that method; since `request.match_query` is still used in the `fuzzy_rank` call, keep the reconstruction call.

---

## State changes summary

`_PathSearchRequest` does **not** gain new fields. Its existing `batch_key` field changes meaning: it now carries `f"{token}:{raw_fragment}"` instead of the raw fragment alone. The `root` field continues to hold the resolved base directory (it is populated from the schedule-time `cwd` override after Step 4). No field renames required.

`_PathCompletionMixin` / `HermesInput` gain two new instance fields:
- `_path_search_token: int` — monotonic counter, incremented at each schedule.
- `_current_batch_key: str` — the token-prefixed key of the last dispatched search, used by `on_path_search_provider_batch` for staleness checks.

---

## Tests (6)

All tests live in `tests/tui/test_path_search_token.py`. Tests mock `_PathCompletionMixin` in isolation (no full Textual pilot required).

**Common test harness pattern:** subclass `_PathCompletionMixin` directly, stub `self.screen.query_one` to return a `MagicMock()` for both `PathSearchProvider` and `VirtualCompletionList`, stub `self.set_timer` to capture the callback (`captured = []; mixin.set_timer = lambda delay, cb: captured.append(cb)`), stub `self._current_trigger` with a `CompletionTrigger` whose `context` is `CompletionContext.PATH_REF` and `fragment` set to the test fragment, and stub `self.app.get_working_directory` as needed. Set `self._raw_candidates = []`, `self._path_search_token = 0`, and `self._current_batch_key = ""` in setup. Note: `_current_batch_key` is set inside `_fire_path_search`, not inside `_show_path_completions` — any test that needs `_current_batch_key` to reflect the scheduled search must fire the captured callback after calling `_show_path_completions`.

- `test_stale_token_batch_dropped` — set `mixin._path_search_token = 1` and `mixin._current_batch_key = "1:src/"`. Then set `mixin._current_batch_key = "2:src/"` (simulating a second schedule that bumped the token). Construct `msg = PathSearchProvider.Batch(query="1:src/", batch=[<one PathCandidate>], final=True)` and call `mixin.on_path_search_provider_batch(msg)` directly. Assert `mixin._raw_candidates == []` — the batch is dropped because `msg.query == "1:src/"` but `mixin._current_batch_key == "2:src/"`.

- `test_same_fragment_different_cwd_isolated` — stub `_working_directory()` to return `Path("/a")`; call `_show_path_completions("src/")` then fire `captured[0]()` (token → 1, `_current_batch_key` → `"1:src/"`). Stub `_working_directory()` to return `Path("/b")`; call `_show_path_completions("src/")` then fire `captured[1]()` (token → 2, `_current_batch_key` → `"2:src/"`). Construct `msg = PathSearchProvider.Batch(query="1:src/", batch=[<one PathCandidate>], final=True)` and call `on_path_search_provider_batch(msg)`. Assert `_raw_candidates == []` — `msg.query="1:src/"` does not match `_current_batch_key="2:src/"`.

- `test_backspace_retype_does_not_merge_stale_candidates` — call `_show_path_completions("s")` then fire `captured[0]()` (token → 1, `_current_batch_key` → `"1:s"`). Call `_show_path_completions("s")` again then fire `captured[1]()` (token → 2, `_current_batch_key` → `"2:s"`). Construct `msg = PathSearchProvider.Batch(query="1:s", batch=[<one PathCandidate>], final=True)` and call `on_path_search_provider_batch(msg)`. Assert `_raw_candidates == []` — stale batch from token=1 dropped because `msg.query="1:s" != _current_batch_key="2:s"`.

- `test_cwd_captured_at_schedule_time` — stub `set_timer` to capture its second argument (the partial callback) instead of scheduling it: `captured = []; mixin.set_timer = lambda delay, cb: captured.append(cb)`. Stub `_working_directory()` to return `Path("/proj")`. Call `_show_path_completions("docs/")`. Then re-stub `_working_directory()` to return `Path("/other")`. Call `captured[0]()` to fire the debounce callback. Assert `provider_mock.search.call_args[0][1] == Path("/proj")` — the second positional arg to `provider.search` is `root`, and it must be the schedule-time cwd (`/proj`), not the post-schedule cwd (`/other`).

- `test_token_increments_monotonically` — call `_show_path_completions("a")`, `_show_path_completions("b")`, `_show_path_completions("c")`. Assert `mixin._path_search_token == 3`.

- `test_request_batch_key_includes_token` — stub `_current_trigger` with `context=CompletionContext.PATH_REF`, `fragment="notes/"`. Stub `set_timer` to capture the callback as above. Call `_show_path_completions("notes/")` (token → 1). Fire `captured[0]()`. Assert `provider_mock.search.call_args[0][0] == "1:notes/"` — the first positional arg to `provider.search` is the `batch_key` and must be `f"{token}:{raw_fragment}"` = `"1:notes/"`. (When `context=PATH_REF`, `_resolve_path_search_request` sets `raw = trig.fragment = "notes/"`, so `batch_key` before token-prefixing is `"notes/"`.)

---

## Implementation order

1. Add `_path_search_token: int = 0` and `_current_batch_key: str = ""` class-level declarations to `_PathCompletionMixin` in `_path_completion.py`, and add `self._path_search_token: int = 0` + `self._current_batch_key: str = ""` to `HermesInput.__init__` in `widget.py` (Steps 1 + 6).
2. Add `from functools import partial` import to `_path_completion.py` if not present.
3. Update `_resolve_path_search_request` to accept `cwd: Path | None = None` override (Step 4) — this has no callers to update yet and is safe to land first.
4. Update `_show_path_completions` to increment token, capture cwd, and use `partial` for the timer callback (Step 2).
5. Update `_fire_path_search`: change signature, add stale guard, pass `cwd=cwd` to `_resolve_path_search_request`, reconstruct `_PathSearchRequest` with token-prefixed `batch_key`, and assign `self._current_batch_key = request.batch_key` (Steps 3 + 5 + 6). **Depends on steps 3 and 4.**
6. Update `on_path_search_provider_batch`: replace `message.query != request.batch_key` with `message.query != self._current_batch_key` (Step 6). **Depends on step 5.**
7. Write tests.
