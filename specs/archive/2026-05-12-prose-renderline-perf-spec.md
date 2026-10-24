# Prose render_line — O(N²) → O(log N) prefix-sum spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** EXC-M2
**Test file:** `tests/tui/test_prose_owner_line_perf.py`
**Estimated tests:** 6

---

## Summary

`widgets/prose.py::_owner_line_for_visual_y` is O(N) per call: it walks `range(self._logical_count)` summing `_logical_visual_rows[i]`. It is invoked once per visible row per `render_line` — N visible rows × N logical lines → O(N²) per repaint. With inline images amplifying logical-line counts, this becomes the dominant cost for long prose. Replace with a cumulative prefix-sum array maintained on the same mutation paths that already touch `_logical_visual_rows`, and use `bisect_right` for O(log N) lookup.

---

## EXC-M2 — Linear walk per render_line call

### Problem

`hermes_cli/tui/widgets/prose.py:553` (approximate):
```python
def _owner_line_for_visual_y(self, content_y: int) -> tuple[int, int]:
    """Map a content-row index to (logical_line_index, row_in_line).

    Returns (-1, 0) for plain text lines (caller falls back to parent render_line).
    """
    cumulative = 0
    for logical_idx in range(self._logical_count):
        n_rows = self._logical_visual_rows.get(logical_idx, 1)
        if cumulative + n_rows > content_y:
            is_inline = logical_idx in self._inline_lines
            return (logical_idx if is_inline else -1, content_y - cumulative)
        cumulative += n_rows
    return (-1, 0)
```

Caller at `render_line` (L259):
```python
owner_index, row_in_line = self._owner_line_for_visual_y(content_y)
if owner_index in self._inline_lines:
    return self._render_inline_line(owner_index, row_in_line, scroll_x, content_y)
return super().render_line(y)
```

The function returns a `tuple[int, int]`: `(logical_line_index_or_minus1, row_in_line)`. The sentinel `-1` signals a plain-text line; the second element gives the visual row offset within the matched logical line.

Mutation paths for `_logical_visual_rows`:
- `on_resize` (L268) — rebuilds paint plans; mutates `_logical_visual_rows[idx]` per line in the loop at L287
- `write` (L230) — sets `_logical_visual_rows[idx]` and increments `_logical_count`
- `write_inline` (L82) — delegates to `write`, which sets `_logical_visual_rows`; `_do_reflow` clears and replays
- `_do_reflow` (L308) — calls `_logical_visual_rows.clear()` then replays all writes via `write_inline`

Note: `_prerender_line_images` (L356) does NOT directly mutate `_logical_visual_rows`; it only populates the image cache and triggers a refresh. It is not a rebuild site.

Each mutation path above must call `_rebuild_visual_row_offsets()` after the mutation completes.

### Fix

1. Add `self._visual_row_offsets: list[int] = [0]` to `__init__` (alongside the existing `_logical_visual_rows` dict, at approximately L59). Invariant: `_visual_row_offsets[i] = sum(_logical_visual_rows[j] for j in range(i))` for `i in 0..N`. So `_visual_row_offsets[0] == 0`; `_visual_row_offsets[N] == total visual rows`. Length is always `_logical_count + 1`.

2. Add a helper `_rebuild_visual_row_offsets(self) -> None` used only on resize and reflow (O(N) full rebuild):
   ```python
   def _rebuild_visual_row_offsets(self) -> None:
       offsets: list[int] = [0]
       for i in range(self._logical_count):
           offsets.append(offsets[-1] + self._logical_visual_rows.get(i, 1))
       self._visual_row_offsets = offsets
   ```

3. In `write` (L230), replace the `_logical_count += 1` line with an **incremental append** so the per-write cost stays O(1):
   ```python
   n_rows = delta if delta > 0 else self._logical_visual_rows.get(idx, 1)
   self._visual_row_offsets.append(self._visual_row_offsets[-1] + n_rows)
   self._logical_count += 1
   ```
   Do NOT call `_rebuild_visual_row_offsets()` in `write` — that would make streaming O(N²) again.

4. In `_do_reflow` (L308), reset `_visual_row_offsets` to `[0]` alongside the other clears (before `super()._do_reflow()`), then call `_rebuild_visual_row_offsets()` once at the very end (after draining pending ops at L331). The incremental appends during replay will have already built the list; the final rebuild ensures correctness after the drain step.

5. In `on_resize` (L268), call `_rebuild_visual_row_offsets()` at the end of the layout loop (after L287), since `on_resize` mutates multiple entries non-incrementally.

6. Replace `_owner_line_for_visual_y` with a bisect-based lookup that preserves the existing `tuple[int, int]` return contract:
   ```python
   def _owner_line_for_visual_y(self, content_y: int) -> tuple[int, int]:
       """Map a content-row index to (logical_line_index, row_in_line).

       Returns (-1, 0) for plain text lines (caller falls back to parent render_line).
       """
       if self._logical_count == 0:
           return (-1, 0)
       # bisect_right gives the first offset strictly greater than content_y;
       # subtract 1 to get the logical line that owns this visual row.
       logical_idx = bisect.bisect_right(self._visual_row_offsets, content_y) - 1
       logical_idx = max(0, min(logical_idx, self._logical_count - 1))
       is_inline = logical_idx in self._inline_lines
       row_in_line = content_y - self._visual_row_offsets[logical_idx]
       return (logical_idx if is_inline else -1, row_in_line)
   ```
7. Add `import bisect` at the top of `prose.py` if not already present (it is not currently imported there).

Note: existing tests in `tests/tui/test_inline_prose.py` (`test_owner_line_for_visual_y_plain_returns_minus_one`, `test_owner_line_for_visual_y_inline_returns_index`) test the same function. Those tests must continue to pass after the replacement — they constitute a pre-existing regression gate.

### Behavior table

The table covers `(logical_idx_or_sentinel, row_in_line)`. Assume all lines are inline (`self._inline_lines` contains all indices) unless noted.

| `content_y` | `_visual_row_offsets` | `_logical_count` | Expected tuple |
|---|---|---|---|
| 0 | [0, 2, 5, 9] | 3 | (0, 0) |
| 1 | [0, 2, 5, 9] | 3 | (0, 1) |
| 2 | [0, 2, 5, 9] | 3 | (1, 0) |
| 4 | [0, 2, 5, 9] | 3 | (1, 2) |
| 5 | [0, 2, 5, 9] | 3 | (2, 0) |
| 100 | [0, 2, 5, 9] | 3 | (2, 95) — clamped to last logical line |
| 3 | [0, 2, 5, 9] | 3 | (-1, 1) — line 1 is plain text |
| 0 | [0] | 0 | (-1, 0) — empty widget (`_logical_count == 0` guard) |

Row "line 1 is plain text": same offsets but `logical_idx=1` not in `_inline_lines`; sentinel `-1` returned.

### Tests (6)

- `test_owner_line_matches_old_implementation_for_random_inputs` — fuzz: random `_logical_visual_rows`, all lines marked inline; query random `content_y`; assert new function returns same `(logical_idx, row_in_line)` as the linear-walk reference.
- `test_visual_row_offsets_invariant_after_reflow` — after `_do_reflow`, `_visual_row_offsets[i] == sum(_logical_visual_rows[j] for j in range(i))` for all i; length == `_logical_count + 1`.
- `test_visual_row_offsets_updated_on_write_inline` — write inline content; assert `_visual_row_offsets` length and tail value reflect the new line.
- `test_visual_row_offsets_updated_on_resize` — trigger `on_resize`; assert `_visual_row_offsets` rebuilt.
- `test_owner_line_plain_text_returns_sentinel` — logical line not in `_inline_lines`; assert first element of return tuple is `-1`.
- `test_owner_line_perf_under_threshold` — N=1000 lines, 1000 `render_line` calls; assert total time < 50ms (sanity, not a strict perf budget).

---

## Implementation order

1. Add `import bisect` to `prose.py` (if not already present).
2. Add `self._visual_row_offsets: list[int] = [0]` to `__init__` alongside `_logical_visual_rows`.
3. Add `_rebuild_visual_row_offsets()` helper.
4. Wire incremental append into `write` (step 3 of Fix); wire `_rebuild_visual_row_offsets()` into `on_resize` and `_do_reflow` (steps 4–5 of Fix).
5. Replace `_owner_line_for_visual_y` body (same signature `tuple[int, int]`, same sentinel contract).
6. Tests last — fuzz test guards regression against the old linear-walk reference.

---

## Test file layout

```python
# tests/tui/test_prose_owner_line_perf.py

class TestOwnerLineEquivalence: ...      # 2 tests (fuzz + sentinel)
class TestVisualRowOffsetsInvariant: ... # 3 tests (reflow, write_inline, resize)
class TestOwnerLinePerf: ...             # 1 test
# Total: 6 tests
```

The fuzz test should run with `random.seed(0)` for determinism.
