# DESIGN.md Skin Rework — DM-J Export Pipeline Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** DM-J
**Parent spec:** `2026-04-24-design-md-skin-rework-spec.md`
**Test file(s):** `tests/tui/test_design_md_skin.py`
**Estimated tests:** 10

---

## Summary

This child spec adds CI-only DESIGN.md lint and DTCG export checks for bundled
skins. The Hermes runtime reads DESIGN.md directly and never imports generated
token JSON.

---

## DM-J1 — CI lint command

### Problem

The DESIGN.md CLI validates token references, duplicate headings, color formats,
dimension formats, typography objects, and WCAG contrast warnings
(`/home/xush/.claude/skills/design-md/SKILL.md:164`). Hermes runtime cannot call
`npx` on TUI startup because Node and network access are not guaranteed.

### Fix

Add a CI-only command:

```bash
npx -y @google/design.md lint --format json skins/<name>/DESIGN.md
```

The command runs for every bundled `skins/<name>/DESIGN.md`. Local unit tests
that exercise this command must use `pytest.mark.requires_npx` and skip when
`npx` or `@google/design.md` is unavailable. Runtime loader tests must assert no
subprocess is called.

### Behavior table

| Context | `npx` available | Result |
|---|---|---|
| CI | Yes | Lint JSON parsed; errors fail CI; warnings recorded. |
| CI | No | CI setup failure, not a silent pass. |
| Local marked test | No | Test skips with `requires_npx`. |
| Runtime loader | Any | No subprocess call. |

### Tests (3)

- `test_design_md_runtime_loader_does_not_call_npx` monkeypatches subprocess and
  asserts loader code never invokes it.
- `test_design_md_lint_command_builds_expected_args` asserts the exact argv
  shape, including `--format json`.
- `test_design_md_lint_test_skips_without_npx` asserts the marker skip path.

---

## DM-J2 — DTCG export artifact

### Problem

DESIGN.md can export W3C DTCG JSON
(`/home/xush/.claude/skills/design-md/SKILL.md:153`), but Hermes has no artifact
path or consumer contract. Without a path, generated files could drift or be
mistaken for runtime inputs.

### Fix

CI writes one deterministic artifact per bundled skin:

```bash
npx -y @google/design.md export --format dtcg skins/<name>/DESIGN.md > skins/<name>/tokens.dtcg.json
```

The artifact is checked in only for bundled skins. Hermes TUI runtime must not
read it. Future docs-site or downstream-TUI consumers require a separate spec.

### Behavior table

| File | Created by | Read by Hermes runtime |
|---|---|---|
| `skins/catppuccin/DESIGN.md` | Human-authored | Yes |
| `skins/catppuccin/tokens.dtcg.json` | CI/export command | No |
| `skins/catppuccin/lint-report.md` | Conversion process | No |

### Tests (3)

- `test_dtcg_export_path_is_under_skin_directory` asserts the path is
  `skins/<name>/tokens.dtcg.json`.
- `test_dtcg_export_command_is_deterministic` (`@pytest.mark.requires_npx`,
  CI-only; skipped locally without `npx`) asserts the same input produces the
  same JSON text after key sorting across two consecutive `npx export` runs.
- `test_runtime_loader_ignores_tokens_dtcg_json` asserts modifying the export
  file does not change normalized `SkinPayload`.

---

## DM-J3 — WCAG warning capture

### Problem

The parent spec requires WCAG findings to be captured rather than silently
rewriting colors. DESIGN.md lint reports contrast warnings as warning or info
items (`/home/xush/.claude/skills/design-md/SKILL.md:169`).

### Fix

For each bundled skin, write `skins/<name>/lint-report.md` with:

- command argv,
- lint CLI version when available,
- all error, warning, and info rows,
- explicit note that warnings are accepted palette debt unless a later PR
  changes colors.

### Tests (3)

- `test_lint_report_contains_command_and_warning_rows` asserts both are present.
- `test_lint_report_required_for_each_bundled_design_md` asserts each bundled
  DESIGN.md directory has a report.
- `test_lint_report_front_matter_has_warning_baseline` asserts each report's
  front matter declares a non-negative `warning_baseline: <int>` used by the
  regression gate.

---

## Implementation order

1. DM-J1 first so CI can validate source files.
2. DM-J3 second so contrast warnings have an approved record.
3. DM-J2 third so export artifacts are generated from already-linted inputs.

---

## Test plan

Run only:

```bash
source venv/bin/activate
python -m pytest tests/tui/test_design_md_skin.py -q
```

Tests that require Node must be marked `requires_npx` and skipped locally when
the binary is absent.

---

## Open questions

_(none — see decisions below)_

## Decisions

- **CI failure threshold:** CI fails on lint **errors** only. WCAG **warnings**
  are recorded in `skins/<name>/lint-report.md` (DM-J3) and counted; the warning
  count for each bundled skin is committed as a baseline integer in
  `skins/<name>/lint-report.md` front matter. CI fails when the new run
  produces **more** warnings than the committed baseline (regression gate)
  but does not fail on the existing baseline. Reason: the four bundled skins
  carry pre-existing palette debt (low-contrast accent dims) that we don't
  rewrite in this migration; gating on absolute warning count would either
  block the migration PR or force silent palette changes — both rejected by
  parent DM-G. Test `test_lint_warning_baseline_regression_gate`
  (`requires_npx`, CI-only) asserts the comparison is strict-greater-than.

---

## Internal review log

Review pass 1: 0 HIGH, 0 MEDIUM, 0 LOW. Score: 10/10.

Review pass 2 (post-implementation pre-flight): MED — DM-J2 determinism test
required `npx` but did not name the marker. Fixed by adding
`@pytest.mark.requires_npx`. LOW — WCAG fail policy resolved: errors fail CI,
warnings tracked against per-skin baseline; +1 test for baseline regression
gate, +1 test for baseline front-matter requirement. Updated test count 8 →
10. 0 HIGH, 0 MEDIUM, 0 LOW after fixes. Score: 10/10.
