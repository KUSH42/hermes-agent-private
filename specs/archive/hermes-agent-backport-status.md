# Hermes renderer backport status

Updated: April 5, 2026
Repo: `NousResearch/hermes-agent`
Issue: `#4518`

This note records the renderer and markdown backports that were applied to the
stacked PR branches in earliest-possible order, the touched test runs used for
verification, and the remaining delta for PR `#5084`.

## Branch status

- PR1 `#4470` `feat/rich-diff-renderer`
  - Added path-distinct diff headers.
  - Fixed `omitted_files` summary off-by-one.
  - Added local test and file-read guard cleanup needed for branch test
    stability.
  - Touched tests: `101 passed`.

- PR2 `#4471` `feat/tool-output-highlighting`
  - Kept bracket/backslash escaping fix at PR2.
  - Kept `width=0` diff rendering fix at PR2.
  - Rebased onto updated PR1.
  - Updated touched tests for PR2 renderer output.
  - Touched tests: `161 passed`.

- PR3 `#4504` `feat/markdown-block-rendering`
  - Rebases onto updated PR2 without reintroducing duplicate PR1 and PR2
    fixes.
  - Preserves PR3 markdown and block rendering work on top of the corrected
    base.
  - Updated paired-diff assertions after rebase.
  - Touched tests: `161 passed`.

- PR4 `#4513` `feat/markdown-stateful-blocks`
  - Rebases onto updated PR3.
  - Keeps stateful block markdown work at PR4.
  - Keeps `reset_suffix` propagation and streaming markdown rendering fix.
  - Restored dropped shared `_strip()` test helper after rebase.
  - Touched tests: `400 passed`.

- PR5 `#4582` `feat/theme-ui-chrome`
  - Rebases onto updated PR4.
  - Keeps skin and theme integration plus syntax and diff theming work.
  - Preserves prose streaming behavior where non-fenced lines pass through to
    the CLI markdown pipeline.
  - Keeps `NO_COLOR` test fixture so style assertions run deterministically.
  - Touched tests: `421 passed`.

## Fix placement by earliest PR

- PR1
  - Path-distinct diff headers.
  - `omitted_files` summary off-by-one.

- PR2
  - Rich markup and bracket escaping.
  - `DiffRenderer.to_lines(width=0)` fallback.

- PR3
  - Blockquote and link correctness and block markdown behavior.

- PR4
  - Stateful block markdown pipeline.
  - Diff line-number fixes.
  - Setext and list false-positive fixes.
  - Reference-definition and link-resolution fixes.
  - Table parsing and rendering fixes.
  - Streaming markdown render path fixes.

- PR5
  - Skin-aware syntax, markdown, diff, and UI chrome integration.
  - Streaming prose pass-through so CLI applies the full markdown pipeline.

## PR `#5084` delta status

Local delta branch: `kush42/pr5084-followup`
Existing delta commit: `1811505e`

That delta already contains the focused fixes PR `#5084` was missing from the
older stack review pass:

- path-distinct diff headers
- `width=0` renderer fallback
- streaming markdown fix in CLI
- `omitted_files` summary count fix

PR `#5084` already contains the later pass-through streaming contract in
`StreamingCodeBlockHighlighter`, so the new PR5 streaming prose fix did not
require an additional delta update.

## Notes

- Full-suite runs on the stacked branches were not used as the acceptance gate.
  Earlier investigation showed unrelated branch-wide failures outside the
  renderer and markdown surface.
- Validation for this backport work used the branch-local touched suites:
  `tests/test_rich_output.py`, `tests/test_display.py`, and on PR1 also
  `tests/tools/test_file_read_guards.py`.
