# Specification workflow

Use specs as an engineering reference library. Keep lasting behavior contracts
separate from proposed changes and dated evidence. This guide recommends the
structure; [AGENTS.md](../AGENTS.md) owns project workflow requirements.

## What exists today

The project points to `~/.hermes/spec-template.md`. That template describes
issue fixes with exact source locations, behavior tables, named tests, and an
implementation order. Its branch and test examples are Textual-specific.

TOD-DL provides a useful reference-library model in
`~/tod-dl/docs/SPECIFICATIONS.md` and `~/tod-dl/specs/INDEX.md`: topic navigation,
owning contracts, open work, and dated reports. No adapted Hermes template was
identified in the inspected locations. Do not assume that a template migration
has already happened.

## Give each document one responsibility

Use the following division when writing new material. Preserve existing paths
until a separate migration accounts for every incoming link.

| Document | Owns | Location |
| --- | --- | --- |
| Reference contract | Lasting behavior and boundaries | Existing owning document in `docs/` |
| Change spec | Exact proposed change and acceptance | `~/.hermes/`, using the project template |
| Subsystem guide | Reading order, source map, and open work links | `docs/` |
| Evidence report | Results for one revision and scope | Dated Markdown report linked from the work item |
| Memory | Durable facts absent from source and history | Project memory locations in `AGENTS.md` |
| Catalog | Discovery metadata | [Spec catalog](spec-catalog.md) |

An index states no requirement. A guide links to requirements. A report records
what was checked. A memory note does not replace a contract.

## Prepare a change spec

Start from the current project template. Add the following information where
the change needs it. These additions do not replace Hermes lifecycle states
with TOD-DL's implementation labels.

1. Name the owning reference section and affected subsystem.
2. Record the branch and commit used to verify source locations.
3. State the user-visible result, scope, and explicit exclusions.
4. Assign stable issue IDs and identify dependencies or superseded specs.
5. State exact behavior for each input, state, and failure case.
6. Name source owners, immediate callers, and shared utilities.
7. Name tests and assertions that can detect a broken requirement.
8. State implementation order and rollback requirements when relevant.
9. Link dated verification evidence after implementation.
10. Update the owning reference when verified behavior changes.

[AGENTS.md](../AGENTS.md#specs) owns the split criteria and lifecycle gates.
Read each spec header before implementation. Preserve nonstandard historical
labels, such as `SUPERSEDED`, in the catalog; do not silently convert them.

For lasting contracts, use stable requirement IDs, behavior tables, ownership
boundaries, source links, test links, and failure behavior. Keep patch snippets
and historical line numbers in change specs. References must remain useful
when implementation lines move.

## Migrate one topic at a time

A metadata catalog makes the existing collection searchable without asserting
that every document is current. Consolidation requires stronger evidence.

1. Select one topic from the subsystem guide.
2. Find all specs that claim ownership of its behavior.
3. Compare those specs with the owning reference, source, and tests.
4. Record contradictory claims and apply the conflict rule in `AGENTS.md`.
5. Propose one owner and link historical specs as supporting evidence.
6. Review the resulting contract before marking any change spec approved.
7. Preserve historical paths until link checks cover a proposed move.

Do not perform a bulk archive based on filename dates or status headers.
An old spec can still own a current contract. An implemented spec can describe
behavior that no longer exists.

## Maintain the catalog

The catalog is a dated snapshot of filenames and the first matching status
header. It contains no inferred approvals or test results. Refresh the snapshot
when specs are added or renamed, or when their source headers change. Preserve
unrecognized and missing headers for review.

Use filename searches for discovery. Read only the selected documents before
implementation. Add links to the subsystem guide when a document becomes a
useful starting point.
