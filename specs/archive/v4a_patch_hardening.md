# Spec: V4A Patch Parser and Fuzzy Match Hardening

## Overview

This spec covers nine confirmed bugs in `tools/patch_parser.py` and
`tools/fuzzy_match.py`, ranging from silent data loss to incorrect match
behaviour. Changes are grouped into three tiers by severity.

---

## Related Work

**Check before merging:**

- **PR #6628** (`Dusk1e:fix/security-v4a-protected-path-bypass`) and
  **PR #6634** (`Dusk1e:fix/v4a-patch-integrity-bypass`) — both opened
  2026-04-09, both touch `tools/patch_parser.py` (`_apply_delete`,
  `_apply_move`). Narrow security fix: adds a deny-list check before `rm`/`mv`.
  No overlap with correctness or fuzzy bugs. **Rebase this branch on whichever
  of these merges first** to avoid conflicts on those two functions.

- **Issue #507** ("Granular Improvements from Roo Code Deep-Dive") — covers a
  meaningful subset of the fuzzy match improvements independently:
  - §2a: indentation preservation after fuzzy match (overlaps Bug 5 intent)
  - §2d: Unicode normalization (overlaps Bug 5 — same idea, different
    implementation path)
  - §2e: detailed error messages with recovery steps (overlaps Bug 6 — strategy
    name surfacing)
  - §2c: CRLF line ending preservation (not covered here — separate gap)

  **Reference #507 in the PR description.** The bugs fixed here (data loss,
  partial apply, parse errors swallowed, threshold 0.10) are not covered by
  #507 and are independently valuable.

---

**Files modified:**
- `tools/patch_parser.py`
- `tools/fuzzy_match.py`
- `tools/file_operations.py` (new abstract method + implementation)
- `tests/tools/test_patch_parser.py` (new and updated tests)
- `tests/tools/test_fuzzy_match.py` (new tests)

---

## Background: How V4A Apply Works Today

```
patch_tool (file_tools.py)
  └─ file_ops.patch_v4a(patch_content)          # file_operations.py:687
       └─ parse_v4a_patch(patch_content)         # patch_parser.py:68
       └─ apply_v4a_operations(ops, file_ops)    # patch_parser.py:209
            for op in operations:
              UPDATE → _apply_update(op, file_ops)
                         read_file(path, limit=10000)   ← BUG 1
                         for hunk: fuzzy_find_and_replace
                         write_file(path, new_content)
              ADD    → _apply_add(op, file_ops)
              DELETE → _apply_delete(op, file_ops)
              MOVE   → _apply_move(op, file_ops)
              on failure: append to errors, CONTINUE  ← BUG 2
```

`fuzzy_find_and_replace` is called from four production sites:
- `tools/patch_parser.py:397` (UPDATE hunk apply)
- `tools/patch_parser.py:412` (context-hint window fallback)
- `tools/file_operations.py:659` (patch_replace mode)
- `tools/skill_manager_tool.py:413` (skill patching)

---

## Tier 1 — Data Loss / Correctness Bugs

### Bug 1: `_apply_update` silently truncates files longer than 2000 lines

**File:** `tools/patch_parser.py:354`

```python
read_result = file_ops.read_file(op.file_path, limit=10000)
```

`read_file` enforces `limit = min(limit, MAX_LINES)` where `MAX_LINES = 2000`
(`file_operations.py:297, 466`). Passing `limit=10000` is silently clamped to
2000. For any file longer than 2000 lines:

1. `read_result.content` contains only lines 1–2000.
2. All hunks locate and patch against the truncated content.
3. `write_file(path, new_content)` overwrites the file with only those 2000
   lines. Lines 2001–N are permanently lost.
4. `read_result.truncated` is `True` and `read_result.hint` names the next
   offset, but `_apply_update` does not inspect either field.

A second issue in the same code path: `_add_line_numbers` truncates any line
longer than `MAX_LINE_LENGTH = 2000` characters by appending `"... [truncated]"`.
`_apply_update` then reconstructs the file content from this output, so lines
> 2000 chars are permanently replaced with truncated versions.

**Fix:** Add `read_file_raw` to `FileOperations`.

```python
# tools/file_operations.py — abstract interface (class FileOperations)
@abstractmethod
def read_file_raw(self, path: str) -> ReadResult:
    """Read the complete file content as a plain string.

    No pagination, no line-number prefixes, no per-line truncation.
    Returns ReadResult with .content = full file text, .error set on
    failure. Always reads to EOF regardless of file size.
    """
```

```python
# tools/file_operations.py — ShellFileOperations implementation
def read_file_raw(self, path: str) -> ReadResult:
    path = self._expand_path(path)
    stat_cmd = f"wc -c < {self._escape_shell_arg(path)} 2>/dev/null"
    stat_result = self._exec(stat_cmd)
    if stat_result.exit_code != 0:
        return self._suggest_similar_files(path)
    try:
        file_size = int(stat_result.stdout.strip())
    except ValueError:
        file_size = 0
    if self._is_image(path):
        return ReadResult(is_image=True, is_binary=True, file_size=file_size)
    sample_result = self._exec(f"head -c 1000 {self._escape_shell_arg(path)} 2>/dev/null")
    if self._is_likely_binary(path, sample_result.stdout):
        return ReadResult(
            is_binary=True, file_size=file_size,
            error="Binary file — cannot display as text."
        )
    cat_result = self._exec(f"cat {self._escape_shell_arg(path)}")
    if cat_result.exit_code != 0:
        return ReadResult(error=f"Failed to read file: {cat_result.stdout}")
    return ReadResult(content=cat_result.stdout, file_size=file_size)
```

Update `_apply_update` to use `read_file_raw`:

```python
def _apply_update(op: PatchOperation, file_ops: Any) -> Tuple[bool, str]:
    read_result = file_ops.read_file_raw(op.file_path)   # ← was read_file(..., limit=10000)
    if read_result.error:
        return False, f"Cannot read file: {read_result.error}"
    current_content = read_result.content
    # No line-number stripping needed — read_file_raw returns plain content
    ...
```

Remove the entire line-number stripping loop (lines 360–372) from `_apply_update`.

**Tests to add:**
- `test_apply_update_file_over_2000_lines`: create a 2500-line FakeFileOps,
  apply a hunk targeting line 2200, assert written content has all 2500 lines.
- `test_apply_update_line_over_2000_chars`: file contains a 3000-char line,
  apply an unrelated hunk, assert the long line is preserved verbatim in output.

---

### Bug 2: `apply_v4a_operations` continues after a failure

**File:** `tools/patch_parser.py:230–265`

When operation N fails, operations N+1 … M are applied anyway. The final
`PatchResult` reports `success=False`, but by then the filesystem is partially
modified. There is no rollback.

**Fix:** Add a pre-validation pass before any writes.

Split `apply_v4a_operations` into two phases:

**Phase 1 — Validate:** read all UPDATE targets, simulate every hunk against
in-memory content (fuzzy match only, no writes), collect all errors. For ADD,
check parent dir is accessible. For DELETE, verify the file exists. For MOVE,
verify source exists and destination does not.

**Phase 2 — Apply:** only runs if Phase 1 produced zero errors. Apply all
operations. A failure here (e.g. a race condition between validation and apply)
is reported with a note that state may be inconsistent; the LLM should run
`git diff` to assess.

Add a private helper:

```python
def _validate_operations(
    operations: List[PatchOperation],
    file_ops: Any,
) -> List[str]:
    """
    Validate all operations against current file contents without writing.
    Returns a list of error strings; empty list means all operations are valid.

    For UPDATE: simulates hunk application in order so that later hunks
    validate against post-earlier-hunk content (matching apply order).
    """
    errors: List[str] = []

    for op in operations:
        if op.operation == OperationType.UPDATE:
            read_result = file_ops.read_file_raw(op.file_path)
            if read_result.error:
                errors.append(f"{op.file_path}: {read_result.error}")
                continue

            simulated = read_result.content
            for hunk in op.hunks:
                search_lines = [l.content for l in hunk.lines if l.prefix in (' ', '-')]
                if not search_lines:
                    # Addition-only hunk: validate context hint uniqueness
                    if hunk.context_hint:
                        occurrences = _count_occurrences(simulated, hunk.context_hint)
                        if occurrences == 0:
                            errors.append(
                                f"{op.file_path}: addition-only hunk context hint "
                                f"'{hunk.context_hint}' not found"
                            )
                        elif occurrences > 1:
                            errors.append(
                                f"{op.file_path}: addition-only hunk context hint "
                                f"'{hunk.context_hint}' is ambiguous "
                                f"({occurrences} occurrences)"
                            )
                    continue

                search_pattern = '\n'.join(search_lines)
                replace_lines = [l.content for l in hunk.lines if l.prefix in (' ', '+')]
                replacement = '\n'.join(replace_lines)

                _, count, match_error = fuzzy_find_and_replace(
                    simulated, search_pattern, replacement, replace_all=False
                )
                if count == 0:
                    label = f"'{hunk.context_hint}'" if hunk.context_hint else "(no hint)"
                    errors.append(
                        f"{op.file_path}: hunk {label} not found — {match_error}"
                    )
                else:
                    # Advance simulation so subsequent hunks validate correctly
                    simulated, _, _ = fuzzy_find_and_replace(
                        simulated, search_pattern, replacement, replace_all=False
                    )

        elif op.operation == OperationType.DELETE:
            read_result = file_ops.read_file_raw(op.file_path)
            if read_result.error:
                errors.append(
                    f"{op.file_path}: file not found for deletion"
                )

        elif op.operation == OperationType.MOVE:
            src_result = file_ops.read_file_raw(op.file_path)
            if src_result.error:
                errors.append(f"{op.file_path}: source file not found for move")
            dst_result = file_ops.read_file_raw(op.new_path)
            if dst_result.error is None:
                errors.append(
                    f"{op.new_path}: destination already exists — move would overwrite"
                )

        # ADD: parent directory creation is handled by write_file; no pre-check needed.

    return errors
```

Helper for counting occurrences without regex:
```python
def _count_occurrences(text: str, pattern: str) -> int:
    count = 0
    start = 0
    while True:
        pos = text.find(pattern, start)
        if pos == -1:
            break
        count += 1
        start = pos + 1
    return count
```

Update `apply_v4a_operations`:

```python
def apply_v4a_operations(
    operations: List[PatchOperation],
    file_ops: Any,
) -> 'PatchResult':
    from tools.file_operations import PatchResult

    if not operations:
        return PatchResult(success=True)

    # Phase 1: validate all operations before writing anything
    validation_errors = _validate_operations(operations, file_ops)
    if validation_errors:
        return PatchResult(
            success=False,
            error='; '.join(validation_errors),
        )

    # Phase 2: apply — all hunks are known to match at this point
    files_modified = []
    files_created = []
    files_deleted = []
    all_diffs = []
    apply_errors = []

    for op in operations:
        try:
            if op.operation == OperationType.ADD:
                ok, diff = _apply_add(op, file_ops)
                if ok:
                    files_created.append(op.file_path)
                    all_diffs.append(diff)
                else:
                    apply_errors.append(f"Failed to add {op.file_path}: {diff}")
            elif op.operation == OperationType.DELETE:
                ok, diff = _apply_delete(op, file_ops)
                if ok:
                    files_deleted.append(op.file_path)
                    all_diffs.append(diff)
                else:
                    apply_errors.append(f"Failed to delete {op.file_path}: {diff}")
            elif op.operation == OperationType.MOVE:
                ok, diff = _apply_move(op, file_ops)
                if ok:
                    files_modified.append(f"{op.file_path} -> {op.new_path}")
                    all_diffs.append(diff)
                else:
                    apply_errors.append(f"Failed to move {op.file_path}: {diff}")
            elif op.operation == OperationType.UPDATE:
                ok, diff = _apply_update(op, file_ops)
                if ok:
                    files_modified.append(op.file_path)
                    all_diffs.append(diff)
                else:
                    apply_errors.append(f"Failed to update {op.file_path}: {diff}")
        except Exception as e:
            apply_errors.append(f"Error processing {op.file_path}: {e}")

    lint_results = {}
    for f in files_modified + files_created:
        if hasattr(file_ops, '_check_lint'):
            lint_results[f] = file_ops._check_lint(f).to_dict()

    combined_diff = '\n'.join(all_diffs)

    if apply_errors:
        return PatchResult(
            success=False,
            diff=combined_diff,
            files_modified=files_modified,
            files_created=files_created,
            files_deleted=files_deleted,
            lint=lint_results or None,
            error='; '.join(apply_errors)
            + ' (Note: validation passed — state may be inconsistent; run `git diff` to assess)',
        )

    return PatchResult(
        success=True,
        diff=combined_diff,
        files_modified=files_modified,
        files_created=files_created,
        files_deleted=files_deleted,
        lint=lint_results or None,
    )
```

**Note on validation cost:** Each UPDATE target is read twice — once in
validation and once in apply. For typical patches (2–10 files, each < 1 MB)
this overhead is negligible. For patches over very large files, the double-read
is justified by the correctness guarantee.

**Tests to add:**
- `test_partial_failure_is_prevented`: two UPDATE ops, first valid, second has
  a hunk that won't match. Assert `result.success == False`, assert the first
  file was NOT written (FakeFileOps tracks calls to write_file).
- `test_all_valid_ops_apply`: three ops all valid. Assert all three files
  written, `result.success == True`.
- `test_validation_error_message_names_file`: bad hunk in file B. Assert error
  string contains `"B"`.

---

### Bug 3: `parse_v4a_patch` never signals errors

**File:** `tools/patch_parser.py:68,206`

The function signature promises `Tuple[List[PatchOperation], Optional[str]]`
where the second element is an error string. Line 206 always returns
`(operations, None)`. A patch string consisting entirely of garbage text
returns `([], None)` — indistinguishable from a legitimately empty patch.

**Fix:** Validate the parsed result and return an error for clearly malformed
input.

Rules for returning an error (non-empty `patch_content` only):
1. At least one `*** Begin Patch` marker found but zero operations parsed.
2. Any UPDATE operation has zero hunks AND its file path is empty.
3. Any MOVE operation is missing `new_path`.

```python
def parse_v4a_patch(patch_content: str) -> Tuple[List[PatchOperation], Optional[str]]:
    ...
    # (existing parse logic unchanged)
    ...

    # Post-parse validation
    if patch_content.strip():
        has_begin_marker = '*** Begin Patch' in patch_content or '***Begin Patch' in patch_content
        if has_begin_marker and not operations:
            return [], "Patch contains *** Begin Patch marker but no valid operations were parsed"

        for op in operations:
            if not op.file_path.strip():
                return [], f"Parsed operation with empty file path (operation type: {op.operation.value})"
            if op.operation == OperationType.MOVE and not (op.new_path or '').strip():
                return [], f"Move operation for '{op.file_path}' is missing a destination path"

    return operations, None
```

**Note:** The existing test `test_empty_patch_returns_empty_ops` asserts
`([], None)` for an empty string. This remains valid because `patch_content.strip()`
is falsy for empty input — the validation block is skipped.

The test `test_no_begin_marker_still_parses` also remains valid — no Begin
marker means `has_begin_marker` is False, so the "has marker but no ops" check
doesn't fire.

**Tests to add:**
- `test_begin_marker_with_no_ops_returns_error`: `"*** Begin Patch\n*** End Patch"` (begin/end but no file operations) → error is not None.
- `test_empty_file_path_returns_error`: manually construct a patch string where a file path is whitespace-only.
- `test_move_missing_destination_returns_error`: `"*** Move File: foo.py"` (no `->`) — currently parses with `new_path=None`, should return error.

---

## Tier 2 — Incorrect Match Behaviour

### Bug 4: Strategy 7 similarity threshold is dangerously low

**File:** `tools/fuzzy_match.py:294`

```python
threshold = 0.10 if candidate_count == 1 else 0.30
```

When there is exactly one candidate (i.e. the first and last lines match
uniquely), the similarity threshold for the middle section is **10%**. A block
where only 1 in 10 middle lines bears any resemblance to the pattern will
still match. In files with repetitive structure (many similar function
definitions, boilerplate classes, generated code), this silently replaces the
wrong block.

**Fix:** Raise the single-candidate threshold to 0.50.

```python
threshold = 0.50 if candidate_count == 1 else 0.30
```

**Rationale:** 0.50 means at least half the middle lines must be ≥ 80%
similar (per `SequenceMatcher.ratio`) to the pattern. This is still looser
than strategies 1–6, which is correct for strategy 7's role as near-last-resort,
but eliminates the egregious false-positive risk at 0.10.

Strategy 8 (context_aware) retains its 0.50 threshold at line 341 — no change.

**Impact:** No existing tests exercise strategy 7 behaviour directly. The
threshold change could theoretically make a currently-passing fuzzy match fall
back to strategy 8 or fail. In practice, if a match genuinely requires strategy
7, raising the threshold to 0.50 ensures the middle content is at least half
similar to what was specified — which is the correct expectation.

**Tests to add:**
- `test_strategy7_rejects_low_similarity_middle`: two functions with identical
  first/last lines but entirely different bodies. Assert the correct one is
  replaced and the other is untouched.
- `test_strategy7_accepts_high_similarity_middle`: same setup but with ≥50%
  line similarity. Assert match succeeds.

---

### Bug 5: Unicode characters bypass strategies 1–6

**File:** `tools/fuzzy_match.py:43–47, 266`

`_unicode_normalize` (smart double quotes `""` → `"`, smart single quotes `''`
→ `'`, em-dash `—` → `--`, en-dash `–` → `-`, ellipsis `…` → `...`,
non-breaking space → space) is applied only inside `_strategy_block_anchor`
(strategy 7). Strategies 1–6 receive the raw strings.

LLM-generated old_string values frequently contain smart quotes or em-dashes
when the model "typographically improves" the patch it's generating. These fail
strategies 1–6 and fall through to the more permissive strategy 7, risking an
incorrect match where an exact match should have succeeded.

**Fix:** Apply `_unicode_normalize` to both `content` and `old_string` at the
top of `fuzzy_find_and_replace`, before entering the strategy loop.

```python
def fuzzy_find_and_replace(
    content: str, old_string: str, new_string: str,
    replace_all: bool = False,
) -> Tuple[str, int, Optional[str]]:
    if not old_string:
        return content, 0, "old_string cannot be empty"
    if old_string == new_string:
        return content, 0, "old_string and new_string are identical"

    # Normalize Unicode typography before strategy matching.
    # This ensures LLM-generated smart quotes / em-dashes match ASCII originals
    # in strategies 1–6 rather than falling through to the fuzzy strategies.
    norm_content = _unicode_normalize(content)
    norm_old = _unicode_normalize(old_string)

    strategies = [
        ("exact",                  _strategy_exact),
        ("line_trimmed",           _strategy_line_trimmed),
        ("whitespace_normalized",  _strategy_whitespace_normalized),
        ("indentation_flexible",   _strategy_indentation_flexible),
        ("escape_normalized",      _strategy_escape_normalized),
        ("trimmed_boundary",       _strategy_trimmed_boundary),
        ("block_anchor",           _strategy_block_anchor),
        ("context_aware",          _strategy_context_aware),
    ]

    for strategy_name, strategy_fn in strategies:
        matches = strategy_fn(norm_content, norm_old)
        if matches:
            if len(matches) > 1 and not replace_all:
                return content, 0, (
                    f"Found {len(matches)} matches for old_string. "
                    "Provide more context to make it unique, or use replace_all=True."
                )
            # Apply replacements against the ORIGINAL content at the matched positions.
            # Positions from norm_content are character-count-equivalent to original
            # because _unicode_normalize only does 1-to-1 or N-to-fewer replacements.
            # For safety, verify position validity before applying.
            new_content = _apply_replacements(content, matches, new_string)
            return new_content, len(matches), None

    return content, 0, "Could not find a match for old_string in the file"
```

**Important caveat on position mapping:** `_unicode_normalize` replaces some
multi-character sequences with shorter ones (e.g. `—` (1 char) → `--` (2
chars) — wait, that is actually longer). Let me correct this:

The replacements in `UNICODE_MAP` are:
- `\u201c` (1 char) → `"` (1 char) — same length
- `\u201d` (1 char) → `"` (1 char) — same length
- `\u2018` (1 char) → `'` (1 char) — same length
- `\u2019` (1 char) → `'` (1 char) — same length
- `\u2014` (1 char em-dash) → `--` (2 chars) — LONGER
- `\u2013` (1 char en-dash) → `-` (1 char) — same length
- `\u2026` (1 char ellipsis) → `...` (3 chars) — LONGER
- `\u00a0` (1 char NBSP) → ` ` (1 char) — same length

The em-dash and ellipsis replacements make the normalised string LONGER than
the original. This means character positions in `norm_content` do not map
1-to-1 back to `content`. Strategies that compute byte/char offsets (all of
them) would produce wrong positions if applied to `norm_content` but then
used to slice `content`.

**Revised approach:** Instead of normalising the content and running strategies
on it, add a 9th strategy that applies only when the earlier 8 fail, and
normalises both content and pattern before running exact/line-trimmed matching.
This keeps all existing strategies operating on unmodified content, preserving
all existing position mathematics.

```python
def _strategy_unicode_normalized(content: str, pattern: str) -> List[Tuple[int, int]]:
    """
    Strategy 9: Normalize Unicode typography in both content and pattern,
    then run exact and line-trimmed matching on the normalised copies.
    Maps matches back to original positions by locating the original
    text that normalises to the matched span.
    """
    norm_content = _unicode_normalize(content)
    norm_pattern = _unicode_normalize(pattern)

    if norm_content == content and norm_pattern == pattern:
        return []  # No unicode to normalise; skip

    # Run exact match on normalised strings
    norm_matches = _strategy_exact(norm_content, norm_pattern)
    if not norm_matches:
        norm_matches = _strategy_line_trimmed(norm_content, norm_pattern)
    if not norm_matches:
        return []

    # Map normalised positions back to original.
    # Build a forward mapping: original_char_index → normalised_char_index.
    orig_to_norm = _build_orig_to_norm_map(content, norm_content)
    # Invert: normalised_char_index → original_char_index
    norm_to_orig = {v: k for k, v in orig_to_norm.items()}

    original_matches = []
    for norm_start, norm_end in norm_matches:
        orig_start = norm_to_orig.get(norm_start)
        orig_end = norm_to_orig.get(norm_end)
        if orig_start is None or orig_end is None:
            continue
        original_matches.append((orig_start, orig_end))

    return original_matches


def _build_orig_to_norm_map(original: str, normalised: str) -> Dict[int, int]:
    """Build character index mapping from original → normalised string."""
    mapping: Dict[int, int] = {}
    orig_idx = 0
    norm_idx = 0

    while orig_idx < len(original):
        mapping[orig_idx] = norm_idx
        # Check if a multi-char replacement starts at this position
        replaced = False
        for uc_char, repl in UNICODE_MAP.items():
            uc_len = len(uc_char)
            if original[orig_idx:orig_idx + uc_len] == uc_char:
                orig_idx += uc_len
                norm_idx += len(repl)
                replaced = True
                break
        if not replaced:
            orig_idx += 1
            norm_idx += 1

    mapping[orig_idx] = norm_idx  # sentinel for end-of-string
    return mapping
```

Insert `_strategy_unicode_normalized` as strategy 7 in the chain (pushing
existing strategies 7 and 8 to 8 and 9):

```python
strategies = [
    ("exact",                  _strategy_exact),
    ("line_trimmed",           _strategy_line_trimmed),
    ("whitespace_normalized",  _strategy_whitespace_normalized),
    ("indentation_flexible",   _strategy_indentation_flexible),
    ("escape_normalized",      _strategy_escape_normalized),
    ("trimmed_boundary",       _strategy_trimmed_boundary),
    ("unicode_normalized",     _strategy_unicode_normalized),   # NEW — strategy 7
    ("block_anchor",           _strategy_block_anchor),         # was 7, now 8
    ("context_aware",          _strategy_context_aware),        # was 8, now 9
]
```

This is safer than the in-place normalisation approach: all existing strategies
operate on unmodified content with correct positions, and the Unicode strategy
fires only when they all fail.

**Tests to add:**
- `test_smart_quotes_match_exact`: content has `"hello"` (ASCII quotes), old_string has `\u201chello\u201d` (smart quotes). Assert match succeeds.
- `test_em_dash_match`: content has `foo -- bar`, old_string has `foo \u2014 bar`. Assert match.
- `test_no_false_positive_from_unicode_strategy`: content and pattern have no Unicode; strategy should return [] early.

---

### Bug 6: Match strategy not surfaced to caller

**File:** `tools/fuzzy_match.py:50`

Current return: `Tuple[str, int, Optional[str]]` → `(new_content, match_count, error)`.

When strategy 8 (block_anchor) or 9 (context_aware) fires, the caller has no
visibility. For V4A patching, this means the LLM receives no signal that a
fuzzy match was used and should verify the result.

**Fix:** Extend `fuzzy_find_and_replace` to return the strategy name as a
fourth element.

```python
def fuzzy_find_and_replace(
    content: str, old_string: str, new_string: str,
    replace_all: bool = False,
) -> Tuple[str, int, Optional[str], Optional[str]]:
    """
    Returns: (new_content, match_count, error_message, strategy_used)
    strategy_used is None on failure, the strategy name string on success.
    """
```

This is a **breaking change** to the return signature. All four production
callers must be updated to unpack four values:

| File | Current | Updated |
|---|---|---|
| `tools/patch_parser.py:397` | `new_content, count, error =` | `new_content, count, error, strategy =` |
| `tools/patch_parser.py:412` | `window_new, count, error =` | `window_new, count, error, strategy =` |
| `tools/file_operations.py:659` | `new_content, match_count, error =` | `new_content, match_count, error, strategy =` |
| `tools/skill_manager_tool.py:413` | `new_content, match_count, match_error =` | `new_content, match_count, match_error, strategy =` |

In `_apply_update`, surface the strategy in the diff output when it is fuzzy
(strategy 7 or later):

```python
new_content, count, error, strategy = fuzzy_find_and_replace(...)
if count > 0 and strategy not in ("exact", "line_trimmed", "whitespace_normalized",
                                   "indentation_flexible", "escape_normalized",
                                   "trimmed_boundary"):
    logger.warning(
        "patch_parser: fuzzy match used strategy '%s' for hunk in %s — "
        "verify the result is correct",
        strategy, op.file_path,
    )
```

The tool result `diff` field already shows what changed; the warning gives the
LLM explicit signal that manual verification is warranted.

**Tests to add:**
- `test_returns_strategy_name_on_success`: exact match → strategy `"exact"`.
- `test_returns_none_strategy_on_failure`: no match → strategy is None.
- `test_fuzzy_strategy_name_propagated`: whitespace difference → strategy `"whitespace_normalized"` (or whichever fires).

---

## Tier 3 — Low-Severity Correctness Gaps

### Bug 7: Addition-only hunk context hint ambiguity

**File:** `tools/patch_parser.py:427`

```python
hint_pos = new_content.find(hunk.context_hint)
```

`str.find` returns the first occurrence. If `context_hint` appears multiple
times in the file, insertion silently goes to the wrong location with no error
or warning.

This is partly addressed by the validation pass introduced in Bug 2 (which
counts occurrences and returns an error for `> 1`). That fix covers the
pre-validation case. Inside `_apply_update` itself, the same guard should
apply for defence in depth:

```python
if hunk.context_hint:
    occurrences = _count_occurrences(new_content, hunk.context_hint)
    if occurrences == 0:
        return False, f"Addition-only hunk: context hint '{hunk.context_hint}' not found"
    if occurrences > 1:
        return False, (
            f"Addition-only hunk: context hint '{hunk.context_hint}' is ambiguous "
            f"({occurrences} occurrences) — provide a more specific hint"
        )
    hint_pos = new_content.find(hunk.context_hint)
    ...
```

---

### Bug 8: Delete silently succeeds on missing file

**File:** `tools/patch_parser.py:323–325`

```python
if read_result.error and "not found" in read_result.error.lower():
    return True, f"# {op.file_path} already deleted or doesn't exist"
```

A typo in the file path causes a silent success. With the pre-validation pass
from Bug 2, this is caught before apply. The `_apply_delete` function should
nonetheless be updated to return an error rather than success for a missing
file, since the validation and apply paths may diverge in future:

```python
if read_result.error and "not found" in read_result.error.lower():
    return False, f"{op.file_path}: file not found — cannot delete"
```

Note: the pre-validation pass intentionally treats a missing-file delete as an
error (consistent with this change). Code that previously relied on idempotent
delete behaviour must explicitly check for file existence before requesting
deletion.

---

### Bug 9: Move has no preconditions

**File:** `tools/patch_parser.py:337–348`

`_apply_move` runs `mv old new` without verifying that `old` exists or that
`new` does not. A missing source produces a non-zero exit code which is
correctly returned as an error. A pre-existing destination is silently
overwritten by `mv`.

Pre-validation (Bug 2) already catches both cases. Add the same guard inside
`_apply_move` for defence in depth:

```python
def _apply_move(op: PatchOperation, file_ops: Any) -> Tuple[bool, str]:
    src_check = file_ops.read_file_raw(op.file_path)
    if src_check.error:
        return False, f"Source file not found: {op.file_path}"
    dst_check = file_ops.read_file_raw(op.new_path)
    if dst_check.error is None:
        return False, f"Destination already exists: {op.new_path} — move would overwrite"
    mv_result = file_ops._exec(
        f"mv {file_ops._escape_shell_arg(op.file_path)} "
        f"{file_ops._escape_shell_arg(op.new_path)}"
    )
    if mv_result.exit_code != 0:
        return False, mv_result.stdout
    return True, f"# Moved: {op.file_path} -> {op.new_path}"
```

---

## API Changes Summary

### `tools/fuzzy_match.py`

| Change | Type |
|---|---|
| `fuzzy_find_and_replace` returns 4-tuple `(content, count, error, strategy)` | Breaking — all 4 callers must update unpacking |
| New `_strategy_unicode_normalized` inserted as strategy 7 | Additive |
| `_build_orig_to_norm_map` helper added | Additive |
| Strategy 7 (block_anchor) threshold raised from 0.10 to 0.50 | Behaviour change |

### `tools/patch_parser.py`

| Change | Type |
|---|---|
| `_apply_update` uses `read_file_raw` instead of `read_file` | Behaviour change (fixes bug) |
| Line-number stripping loop removed from `_apply_update` | Removal |
| `_validate_operations` function added | Additive |
| `_count_occurrences` helper added | Additive |
| `apply_v4a_operations` runs validation before apply | Behaviour change |
| `apply_v4a_operations` stops continuing after failure | Behaviour change |
| `parse_v4a_patch` returns error for malformed input | Behaviour change |
| Addition-only hunk guards ambiguous context hints | Behaviour change |
| `_apply_delete` returns error on missing file | Behaviour change |
| `_apply_move` checks source exists, destination absent | Behaviour change |

### `tools/file_operations.py`

| Change | Type |
|---|---|
| `read_file_raw(path) -> ReadResult` added to abstract `FileOperations` | Additive |
| `read_file_raw` implemented in `ShellFileOperations` | Additive |

---

## Test Plan

All existing tests in `tests/tools/test_patch_parser.py` and
`tests/tools/test_fuzzy_match.py` must continue to pass after these changes,
with the following exceptions:

**Tests requiring updates:**
- All `FakeFileOps` in `test_patch_parser.py` must add a `read_file_raw`
  method that returns `SimpleNamespace(content=..., error=None)` with raw
  content (no line numbers). The existing `read_file` method can be removed
  from each fake since `_apply_update` no longer calls it.
- Any test that unpacks `fuzzy_find_and_replace` into 3 variables must add a
  fourth discard variable: `new_content, count, err, _ = fuzzy_find_and_replace(...)`.

**New test cases:**

*`test_patch_parser.py`*

| Test | Covers |
|---|---|
| `test_apply_update_file_over_2000_lines` | Bug 1 — truncation |
| `test_apply_update_line_over_2000_chars` | Bug 1 — line truncation |
| `test_partial_failure_is_prevented` | Bug 2 — no partial apply |
| `test_all_valid_ops_apply` | Bug 2 — happy path |
| `test_validation_error_names_file` | Bug 2 — error message |
| `test_validation_simulates_in_order` | Bug 2 — simulation correctness for sequential hunks |
| `test_begin_marker_with_no_ops_returns_error` | Bug 3 |
| `test_move_missing_destination_returns_error` | Bug 3 |
| `test_addition_only_hunk_ambiguous_hint_errors` | Bug 7 |
| `test_addition_only_hunk_hint_not_found_errors` | Bug 7 |
| `test_delete_missing_file_returns_error` | Bug 8 |
| `test_move_missing_source_returns_error` | Bug 9 |
| `test_move_existing_destination_returns_error` | Bug 9 |

*`test_fuzzy_match.py`*

| Test | Covers |
|---|---|
| `test_smart_quotes_match_ascii` | Bug 5 — Unicode normalization |
| `test_em_dash_match` | Bug 5 |
| `test_unicode_strategy_no_false_positive` | Bug 5 |
| `test_returns_strategy_name_exact` | Bug 6 |
| `test_returns_strategy_name_fuzzy` | Bug 6 |
| `test_returns_none_strategy_on_failure` | Bug 6 |
| `test_block_anchor_rejects_low_similarity` | Bug 4 |
| `test_block_anchor_accepts_high_similarity` | Bug 4 |

---

## Non-Goals

- **Backup / rollback of already-written files.** The pre-validation pass
  eliminates partial apply in the normal case. Recovery from a write failure
  mid-apply is left to git. No in-process backup mechanism is added.
- **Concurrency / file locking.** V4A patches are applied synchronously within
  a single agent turn. Cross-turn or cross-agent conflicts are out of scope.
- **Regex support in old_string.** The fuzzy chain already handles common
  LLM-generated variations; regex support is a separate feature.
- **Changing the V4A format itself.** All format parsing is preserved as-is.

---

## Implementation Order

Apply in this order to keep the test suite green at each step:

1. **`read_file_raw`** — add to interface + implementation. Update
   `test_patch_parser.py` FakeFileOps. All existing tests pass.
2. **Bug 1 fix** — `_apply_update` uses `read_file_raw`, remove stripping loop.
   Add two new tests.
3. **`fuzzy_find_and_replace` 4-tuple** — update signature, update all 4
   callers, update test unpacking. All existing tests pass.
4. **Bugs 4, 5, 6** — fuzzy_match.py changes (threshold, unicode strategy,
   strategy name). Add new fuzzy tests.
5. **`_validate_operations` + `_count_occurrences`** — add to patch_parser.
6. **Bug 2 fix** — update `apply_v4a_operations` to use validation pass. Add
   partial-failure tests.
7. **Bug 3 fix** — `parse_v4a_patch` error signalling. Add parse error tests.
8. **Bugs 7, 8, 9** — addition-only hunk guard, delete/move preconditions. Add
   remaining tests.
