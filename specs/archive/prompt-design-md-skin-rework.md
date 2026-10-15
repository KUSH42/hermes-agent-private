# Prompt — DESIGN.md adoption + skin system rework (for Opus)

Paste the section between the `=== BEGIN ===` / `=== END ===` markers as a single user message to a fresh Claude Opus session. The prompt is self-contained — Opus does not need to have seen this conversation.

---

=== BEGIN ===

You are going to migrate the hermes-agent TUI skin system onto Google's **DESIGN.md** open spec (`github.com/google-labs-code/design.md`, Apache-2.0) as the canonical source of truth for visual identity, and fold in the existing `2026-04-24-skin-palette-spec.md` draft in the process. The deliverable for this turn is a **single approved spec document** at `/home/xush/.hermes/2026-04-24-design-md-skin-rework-spec.md` — no code, no tests, no implementation. Iterate the spec to **0 issues / 10/10** before stopping, and flip the header from `DRAFT` → `APPROVED` at the end.

---

## 1. Read before you write

Load these files in full and keep them in mind through the whole drafting loop:

1. `/home/xush/.claude/skills/design-md/SKILL.md` — the DESIGN.md format, CLI (`npx @google/design.md`), lint rules, section order, token types.
2. `/home/xush/.hermes/2026-04-24-skin-palette-spec.md` — existing DRAFT covering SYN-1 (non-hex validator allowlist), SYN-2 (`SkinColors.syntax_scheme` + `resolve_syntax_palette`), SYN-3 (4 bundled skins gain `syntax-scheme`). This work must be **folded into** the new spec, not duplicated alongside it.
3. `/home/xush/.hermes/hermes-agent/hermes_cli/skin_engine.py` — `SYNTAX_SCHEMES`, `load_skin_full`, `validate_skin_payload`, skin loader + field surface.
4. `/home/xush/.hermes/hermes-agent/hermes_cli/tui/theme_manager.py` — `ThemeManager`, `COMPONENT_VAR_DEFAULTS`, `_NON_HEX_COMPONENT_VARS`, `css_variables`, hot reload, `load_with_fallback`.
5. `/home/xush/.hermes/hermes-agent/hermes_cli/tui/hermes.tcss` — every `$var-name` that must stay declared at TCSS parse time.
6. `/home/xush/.hermes/hermes-agent/skins/{matrix,catppuccin,solarized-dark,tokyo-night}.yaml` — the 4 bundled skins, full shape.
7. `/home/xush/.hermes/hermes-agent/hermes_cli/tui/body_renderers/_grammar.py` — `SkinColors` dataclass (`from_app`, `default`, field set).
8. `/home/xush/.claude/skills/hermes-skin/SKILL.md` — the hermes-skin authoring skill (reference surface).
9. Project memory at `/home/xush/.claude/projects/-home-xush--hermes-hermes-agent/memory/` — entries tagged `reference_hermes_skin_skill`, `reference_tcss_variable_gotcha`, `project_skin_palette_spec`, and the RX3 CSS var notes.

Also consult the project rules at `/home/xush/.hermes/hermes-agent/.claude/CLAUDE.md` and `/home/xush/.claude/CLAUDE.md` — especially the spec lifecycle (`DRAFT` / `APPROVED` / `IMPLEMENTED`), the split-before-write criteria (>2 subsystems, >35 tests, risky phases = split), and the spec template at `/home/xush/.hermes/spec-template.md`.

---

## 2. Non-goals for this turn

- Do **not** write production code, tests, or YAML edits. Spec file only.
- Do **not** implement or run the `npx @google/design.md` CLI here. The spec must describe how CI will invoke it.
- Do **not** delete the existing `2026-04-24-skin-palette-spec.md` — the new spec supersedes it; mark the old one `SUPERSEDED BY <new-filename>` in its header as part of the final write.
- Do **not** spawn subagents. Work serially.

---

## 3. Shape of the problem

Current hermes skin architecture has **three parallel surfaces** that all carry color/identity data, with no single source of truth:

| Surface | Owns | Consumed by |
|---|---|---|
| YAML `skins/*.yaml` | `fg`/`bg`/`accent`/`component_vars`/`colors`/`branding`/`spinner`/`syntax_scheme`/`diff` | `skin_engine.load_skin_full`, `ThemeManager._load_path` |
| `COMPONENT_VAR_DEFAULTS` in `theme_manager.py` | Hex defaults for every `$var-name` used by TCSS | Emergency fallback chain; T-grep tests |
| `hermes.tcss` | `$var-name: #hex;` declarations required at TCSS parse time | Textual CSS engine |

Adding one new component var requires edits in **three places** (RX3 contract) and a `_NON_HEX_COMPONENT_VARS` bypass for any non-hex string field (`syntax-theme`, `syntax-scheme`). The SYN-1/2/3 draft tries to patch the syntax-palette subset but does not reshape the authoring flow.

DESIGN.md offers:
- Canonical YAML-frontmatter token shape (`colors`, `typography`, `rounded`, `spacing`, `components`, token refs `{colors.primary}`).
- `npx @google/design.md lint` for structural + WCAG contrast validation.
- `export --format tailwind|dtcg` for downstream tooling.
- Diff-based regression gate (`diff old.md new.md` exits 1 on regression).

The gap: DESIGN.md's schema does not natively carry hermes-specific concerns — `syntax-scheme` palette keys, pygments theme name, spinner frame glyphs, branding text, diff add/del backgrounds at component granularity, non-color fields like `drawbraille-canvas-color`, `fps-hud-bg`, etc. The spec must define an **extension zone** for these and describe the round-trip between DESIGN.md and the existing `ThemeManager` / `SkinColors` / `SYNTAX_SCHEMES` consumers.

---

## 4. Deliverable shape

A single Markdown spec at `/home/xush/.hermes/2026-04-24-design-md-skin-rework-spec.md` with this structure. Use the project spec template as the base.

### 4.1 Header

```
# DESIGN.md Skin Rework

**Status:** DRAFT
**Date:** 2026-04-24
**Branch base:** feat/textual-migration
**Addresses:** DM-1..DM-N, plus SYN-1/SYN-2/SYN-3 (folded in)
**Supersedes:** 2026-04-24-skin-palette-spec.md
**Test file(s):** tests/tui/test_design_md_skin.py (+ extensions to test_skin_palette.py if kept)
**Estimated tests:** <count>
```

### 4.2 Summary

One paragraph. What's changing, why now, what the surface contract becomes.

### 4.3 Migration axes (use these as the top-level issue families)

Each issue needs: **Problem** (with file + line references), **Fix** (precise enough to implement without guessing), **Behavior table** (if ≥2 cases), **Tests** (named, with assertion described). No vague verbs — "handle", "improve", "support" are banned.

Proposed issue families (you choose the final IDs, but cover every axis):

- **DM-A — DESIGN.md schema extension for hermes**: Define the allowed extension keys inside the DESIGN.md YAML frontmatter (e.g. `x-hermes.syntax-scheme`, `x-hermes.spinner`, `x-hermes.branding`, `x-hermes.diff`). Unknown-token-accepted behaviour of the lint CLI must be respected. Specify the exact YAML layout, including how `colors.*` and `components.*` map onto existing `component_vars` entries via token refs.
- **DM-B — Canonical file location**: Where does the DESIGN.md for each skin live (`skins/<name>/DESIGN.md` subdir, or `skins/<name>.design.md`)? How does the legacy `skins/<name>.yaml` coexist during the migration window?
- **DM-C — Loader rework**: Modify `skin_engine.load_skin_full` to detect DESIGN.md vs legacy YAML and normalise both into the same in-memory `SkinPayload`. Describe the mapping table (DESIGN.md key → current skin field). Specify error behaviour when only one form exists.
- **DM-D — `SkinColors` + `SYNTAX_SCHEMES`**: Fold SYN-2 (`syntax_scheme` field, `resolve_syntax_palette`) in. Add any additional fields needed to cover DESIGN.md's `colors.*` surface and the `x-hermes` extension. Keep `from_app` / `default` semantics.
- **DM-E — Validator unification**: Fold SYN-1 (`_NON_HEX_COMPONENT_VARS`) in. Specify how `validate_skin_payload` composes with `npx @google/design.md lint`. Which validator runs when? Is the npx call in-process (subprocess) or CI-only? Specify the `io_boundary.safe_run` contract if in-process.
- **DM-F — TCSS contract**: Every `$var-name` in `hermes.tcss` still needs a declaration at parse time. Describe the build step (or runtime generation) that derives TCSS declarations from the DESIGN.md tokens, and how it interacts with `COMPONENT_VAR_DEFAULTS`.
- **DM-G — Bundled skins conversion**: Exact DESIGN.md files for `matrix`, `catppuccin`, `solarized-dark`, `tokyo-night`. This folds SYN-3. Include a per-skin diff table (old YAML key → new DESIGN.md path). WCAG findings (warnings) should be captured — don't silently rewrite colors to satisfy AA.
- **DM-H — Hot reload**: `ThemeManager.start_hot_reload` watches a directory. Does it watch DESIGN.md files or legacy YAML? Specify the file list and the ~2 s latency contract survives.
- **DM-I — Skill & authoring UX**: Updates to `~/.claude/skills/hermes-skin/SKILL.md` and `skin-reference.md`. Which authoring flow is primary post-migration? What's the 3-edit checklist's new shape?
- **DM-J — Export pipeline**: If `npx @google/design.md export --format dtcg` runs in CI, where does the output go, and which consumers (downstream TUIs, docs site) read it?
- **DM-K — Rollout & deprecation**: Phased order. What's reversible, what's not. When does legacy YAML loader removal land.

Sort SYN-1 into DM-E, SYN-2 into DM-D, SYN-3 into DM-G. Do not repeat their test lists wholesale — rewrite tests to the new surface where the surface has moved.

### 4.4 Implementation order

Required section. Explicit dependency graph: which axis must land before which. Call out any phase that can revert independently (candidate for a split). If any single axis exceeds ~35 tests or touches >2 independent subsystems, split it into a child spec with its own file in `/home/xush/.hermes/` and link from this spec.

### 4.5 Roadmap / phases

Five or six concrete phases. For each: scope, files touched, test count estimate, rollback boundary, exit criterion. Phases must be independently mergeable.

Suggested cut (refine as the draft matures):
- **Phase 0**: Folded SYN-1/2/3 land first on legacy YAML shape (lowest risk; unblocks DM-E/DM-D foundations).
- **Phase 1**: Introduce DESIGN.md loader path behind a feature flag, read-only. Both formats coexist.
- **Phase 2**: Port one bundled skin (`catppuccin` — largest surface) to DESIGN.md; CI compares loader output across both forms for byte-equivalence of `SkinPayload`.
- **Phase 3**: Port remaining 3 skins. Update hermes-skin skill.
- **Phase 4**: Flip default authoring path to DESIGN.md. Legacy YAML loader still present.
- **Phase 5**: Deprecation window complete; remove legacy loader + grep tests.

### 4.6 Test plan

Named test classes per axis. Every test is pure-unit unless it explicitly needs `run_test`. Honour project testing rules: never run `tests/tui/` wholesale; targeted files only. If `npx @google/design.md lint` is called in-process by any test, gate it behind a `pytest.mark.requires_npx` marker and skip if the binary is missing — do not make it a hard dependency.

### 4.7 Open questions

Short, explicit list. One line each.

---

## 5. Quality bar (lifted from `.claude/CLAUDE.md`)

- Every issue has file + line references for the "before" state.
- Every fix is precise enough to implement without guessing.
- No vague verbs ("handle X", "improve Y").
- Behavior tables whenever ≥2 cases differ.
- Named tests with their assertions described inline.
- Implementation order section present when issues have dependencies (they do).
- Every `except` block proposed in fix snippets must re-raise, log with `exc_info=True`, or have an explicit comment explaining why the swallow is correct.

---

## 6. Review loop

1. Draft the full spec end to end.
2. Spawn a fresh reviewer pass in the same session (internal re-read, not a subagent). Flag issues as HIGH / MEDIUM / LOW, with file + line refs and suggested fixes.
3. Apply the HIGH fixes first, then MEDIUM, then LOW. Re-review after each batch.
4. Repeat until a review pass yields 0 issues across all severities and the spec scores 10/10 on the project's internal rubric (precision, completeness, test coverage, implementation-order clarity).
5. Once confirmed, flip the header: `**Status:** DRAFT` → `**Status:** APPROVED`.
6. Edit the old `/home/xush/.hermes/2026-04-24-skin-palette-spec.md` header: add `**Supersedes by:** 2026-04-24-design-md-skin-rework-spec.md` and change `Status: DRAFT` → `Status: SUPERSEDED`.
7. Stop. Do not implement.

Never stop at "production-ready" language — stop only at zero remaining issues and confirmed APPROVED header.

---

## 7. Output expectations

When you finish, respond with:
- The absolute path of the approved spec.
- The final issue IDs and counts (HIGH / MEDIUM / LOW all zero, total test estimate).
- The split decision: single spec, or which axes became child specs with their paths.
- Nothing else.

=== END ===

---

## Notes for the human operator (not part of the prompt)

- Opus should come back with an APPROVED spec plus possibly 1–2 child specs if DM-C/DM-F or DM-G blow past the 35-test / 2-subsystem split thresholds.
- After approval, start a fresh session to implement Phase 0 (folded SYN-1/2/3) against the legacy YAML first — smallest blast radius, unblocks DESIGN.md work without touching the loader.
- The DESIGN.md CLI is npm/Node; plan CI host has `npx` available or pin a vendored copy. This is an open question for Opus to surface.
