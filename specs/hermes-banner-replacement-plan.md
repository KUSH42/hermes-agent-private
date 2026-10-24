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


## Startup cache cleanup

Acceptance C1: `../clear_startup_cache.py` clears the three startup caches
using their owning path functions. Other cache directories remain intact.
Acceptance C2: Repeated cleanup succeeds when caches contain no files.

| Task | Criterion | Dependencies | Bounded change | Verification | State |
| --- | --- | --- | --- | --- | --- |
| C-1 | C1, C2 | None | Add parent-directory cleanup script and clear live caches | Isolated cache fixtures and repeated live execution | complete |

The application regenerates deleted cache files at startup. No deployment
or durable user-data migration occurs. Full repository tests do not exercise
this external script; use isolated filesystem checks instead.

Evidence (2026-10-16, system Python 3): isolated `XDG_CACHE_HOME` fixtures
confirm all three caches clear, an unrelated cache survives, and a second
execution succeeds. Live execution removes 3 banner-data files, 20 geometry
files, and 11 animation files. Immediate repeat removes zero files.
Interactive startup remains unverified. No test file changes occur, so no
single-test runner applies. Skill and memory updates are skipped because
this script changes no TUI implementation or shared behavior and adds no
hidden project facts. Cache path owners remain the imported functions.
