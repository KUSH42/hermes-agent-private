# Specification index

This index links topics to their owners. Status lives in each spec; this index
states no requirement. [OPEN-WORK.md](OPEN-WORK.md) lists incomplete work.
[Reports](reports/) hold dated review and acceptance evidence.

## Workflow

These documents govern new and adopted contracts in this checkout.

- [Specification workflow](WORKFLOW.md): lifecycle, review, authorization,
  acceptance, and evidence ownership.
- [Specification template](TEMPLATE.md): starting structure for new contracts.
- [Instruction and spec comparison](reports/workflow-comparison-2026-10-05.md):
  source comparison, decisions, and limits of this migration.

## Behavior contracts

No tracked design specs were found in this checkout before this workflow was
added. Executable `*.spec.ts` tests are tests, not design specs.
Add each adopted `SPEC-*.md` here exactly once under its topic. Link its
prerequisites from the spec. Do not treat external historical files as current
contracts until their scope and source applicability have been reviewed.

## Historical Textual references

The older Hermes checkout contains a `latestspec/` audit index and Textual
specs. The `tui-development` skill also links historical contracts and module
maps. The comparison report records the sampled files. Those files are
reference material, not acceptance evidence for this checkout. Textual source
adoption remains listed in the open-work register.

## Supplied specification archives

The [source inventory](reports/spec-source-inventory-2026-10-05.md) compares
`~/.hermes (copy)/`, `~/.hermes (another copy)/`, and this checkout. Its
[CSV](reports/spec-source-inventory-2026-10-05.csv) preserves candidate paths,
UTC modification times, sizes, and content hashes. The inventory includes
root-level files, nested checkouts, and worktrees. Later specs occur outside
`latestspec/`; both copies must remain in the candidate search.

Differing versions remain unresolved references. The inventory does not
approve contracts or expand the adoption batch defined in
[WORKFLOW.md](WORKFLOW.md).

The [expanded source comparison](reports/textual-source-comparison-2026-10-05.md)
records additional checkouts, worktrees, a managed source installation, local
source edits, merge conflicts, and Textual version gaps. Its
[focused CSV](reports/textual-source-comparison-2026-10-05.csv) compares Textual
modules, tests, and selected integration files. The broader search finds
additional spec locations beyond the two supplied archives.
