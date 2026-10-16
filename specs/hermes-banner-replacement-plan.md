# Hermes banner replacement plan

Owner: `scripts/skin_banner_assignments.yaml`; generated output:
`hermes_cli/skins/hermes/DESIGN.md`.

Acceptance B1: Generate the Hermes banner from `shitFUCK` with the existing
font and gold colors. The `ansi_shadow` font displays uppercase glyphs.
Acceptance B2: Load the saved skin and confirm regeneration makes no changes.

| Task | Criterion | Dependencies | Bounded change | Verification | State |
| --- | --- | --- | --- | --- | --- |
| B-1 | B1 | None | Change the Hermes word and regenerate its banner | Generator succeeds | complete |
| B-2 | B2 | B-1 | Verify saved output | Skin load succeeds; dry run reports no changes | complete |

No deployment or durable data migration occurs. Restore the assignment and
regenerate to recover the previous banner.

Evidence (2026-10-16, repository venv):
`PYTHONPATH=. venv/bin/python scripts/regen_skin_banners.py --skin hermes --apply`
passes, including the generator's saved-skin load and Rich markup checks.
The same command with `--dry-run` reports `# no changes`.
`git diff --check` passes. Interactive startup remains unverified.

Skill and memory hygiene: skipped; no new reusable behavior, hidden project
facts, lasting corrections, preferences, or external references arise. Full tests are excluded because this changes generated
skin data without changing executable code. No tests are added or changed.
