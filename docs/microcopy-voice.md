# Microcopy Voice Guide

Three voices for flash/hint/toast strings:

- **state**: `Compact: on` · `Clipboard: empty` (lowercase noun; colon-pair; no period)
- **result**: `Color set to {color}` · `Skill canceled` (past-participle; preserves user agency)
- **error**: `⚠ Cannot retry while agent is running` (warn prefix added by `level=WARN` on `_flash_hint`, NOT in the literal string)

## Rules
- Never embed `⚠ ` or `✗ ` in message string literals passed to `_flash_hint`
- Use `level=WARN` for warnings, `level=ERROR` for errors
- Flash hint strings have no terminal punctuation
