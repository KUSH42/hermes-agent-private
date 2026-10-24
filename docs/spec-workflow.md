# Specification workflow

Use specs as an engineering reference library. Keep lasting behavior contracts
separate from proposed changes and dated evidence. This guide recommends the
structure; [AGENTS.md](../AGENTS.md) owns project workflow requirements.

## What exists today

The tracked [concept template](concept-template.md) defines shared contracts.
The tracked [spec template](spec-template.md) defines concrete changes,
acceptance criteria, execution tasks, and evidence. Specs and plans live in
`specs/`; archived material lives in `specs/archive/`.

The [current handover](../.handoff/HANDOVER.md) identifies active work and
stopped or deferred workstreams. The
[completion plan](../specs/tool-placement-completion-plan.md) owns its
cross-spec backlog. A new task list must not duplicate that backlog.

## Give each document one responsibility

Use the following division when writing new material. Preserve existing paths
until a separate migration accounts for every incoming link.

| Document | Owns | Location |
| --- | --- | --- |
| Concept or reference contract | Lasting behavior and boundaries | Owning document in `docs/`; use the concept template for a new shared contract |
| Change spec | Exact proposed change and acceptance | `specs/`, using the spec template |
| Execution plan | Task order, dependencies, progress, and evidence links | Execution section in the owning spec, or a linked plan in `specs/` |
| Subsystem guide | Reading order, source map, and open work links | `docs/` |
| Evidence report | Results for one revision and scope | Dated Markdown report linked from the work item |
| Memory | Durable facts absent from source and history | Project memory locations in `AGENTS.md` |
| Catalog | Discovery metadata | [Spec catalog](spec-catalog.md) |

An index states no requirement. A guide links to requirements. A report records
what was checked. A memory note does not replace a contract.

## Prepare a change spec

Start from the [spec template](spec-template.md). Keep shared requirements in
their owning concepts. The template owns task states and evidence fields;
project instructions own approval and implementation gates.

1. Name the owning reference section and affected subsystem.
2. Record the branch and commit used to verify source locations.
3. State the user-visible result, scope, and explicit exclusions.
4. Assign stable issue IDs and identify dependencies or superseded specs.
5. State exact behavior for each input, state, and failure case.
6. Name source owners, immediate callers, and shared utilities.
7. Name tests and assertions that can detect a broken requirement.
8. State implementation order and rollback requirements when relevant.
9. Link dated verification evidence after implementation.
10. Update the owning reference under its approval rules when behavior changes.

## Prepare a concept

Use the [concept template](concept-template.md) when shared vocabulary,
ownership, lifecycle rules, or invariants need a named owner. A bounded
change can use an existing concept and a change spec without a new concept.

1. Read the affected owners from the [concept map](../AGENTS.md#concept-docs).
2. Name the shared problem, scope, exclusions, and existing contract owners.
3. Define vocabulary, responsibilities, lifecycle, invariants, and failures.
4. Link dependent specs and record any proposed ownership transfer.
5. Record observed drift, assumptions, unknowns, and approval blockers.
6. Follow the owner's approval rules before adopting the contract.

Do not replace an existing concept with a blank template or change its
clauses without the required approval. Drafting starts no review loop.

## Track execution and evidence

Use the task and evidence tables in the
[spec template](spec-template.md#implementation-order). Keep a separate plan
only when work needs independent tracking or spans child specs. Link that
plan from each affected spec; keep one execution list for the scope.

Update task state after each significant step. Keep acceptance results
separate from implementation progress. Record a tested revision, environment,
exact check, observed result, skipped checks, and evidence location. If a
change invalidates evidence, identify the affected criteria and renew their
checks. Approval, a checked task, and passing acceptance have separate
meanings.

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

The catalog is a dated snapshot of tracked Markdown paths in `specs/` and the
first matching status header. It contains no inferred approvals or test
results. Refresh the snapshot when specs are added or renamed, or when their
source headers change. Preserve unrecognized and missing headers for review.
Keep historical candidates without tracked matches explicitly unresolved.

Use filename searches for discovery. Read only the selected documents before
implementation. Add links to the subsystem guide when a document becomes a
useful starting point.
