# Product vision

Status: adopted by the user on 2026-10-19; direction updated on 2026-10-20.
This document owns the product direction for this fork. Change it only with
explicit user approval.

Rift is the working name, subject to change; Hermes Agent is upstream.

## Summary

Rift is a coding environment and agent harness for developers who run their
own models on local hardware or rented GPUs. Developers control code
execution, data, and compute cost. Self-hosting includes a rented node under
the developer's control; owning the hardware is not required.

Fast native tools support token-efficient search, navigation, edits, and
diffs across large codebases. The terminal UI (TUI) and local harness stay
open and free under a permissive license. Individual developers are a primary
audience alongside teams. Paid offerings remain undecided and require demand
evidence before development.

## Decisions

1. Self-hosted agentic development is the focus. A reliable coding workflow
   serves individual developers and teams. TUI polish and speed help adoption;
   they do not by themselves establish willingness to pay.
2. The TUI and the local harness stay open source under a permissive license.
   Do not split them into free and paid parts at this stage. Do not add
   license checks, feature gates, or proprietary layers to them.
3. Glue layers that a user can rebuild in a short time, such as a gRPC
   protocol layer between components, are not a paid boundary.
4. The open development environment combines the TUI, the local harness,
   a user-controlled model server (for example vLLM), and native tools
   (`rg`, `fd`, `fzf`, `bat`, `jq`, `delta`; `docs/native-tools-concept.md`
   owns how product code runs them). The product value is token-efficient
   code navigation: an agent must not read whole files to change one line.
   Inference can run locally or on a rented GPU. Inference location and
   tool execution location are separate choices. A starting configuration
   keeps the repository and tools local while inference runs remotely.
5. The possible paid boundary is production problems that a weekend project
   does not solve:
   - Multi-tenant orchestration at scale: many concurrent agents across a
     cluster, with no deadlocks and with controlled compute cost.
   - Shared-environment security, access control, and central audit logs:
     a record of which binary an agent ran and which data it changed, and
     prevention of destructive commands.
   - A shared team or cloud environment: several developers on one repository,
     with session isolation, sandboxed and containerized execution of the
     native tools and shell, and central token and usage logs.
   These are possible paid offerings, not a decision to serve only companies.
   Basic Docker execution belongs to the open development environment.
6. Test demand before building a paid tier. The test is:
   1. Publish the code on GitHub.
   2. Record a short coding demonstration, not a chat demonstration: the
      agent searches a large repository with native tools, finds symbols,
      makes a change, and shows the diff in the streaming TUI.
   3. Post it in developer communities (for example r/LocalLLaMA or X).
   4. Invite individual developers and teams to report their workflows,
      self-hosting problems, and interest in paid services.
   Test the local-tool, remote-inference workflow in the demonstration too.
   Evidence of unmet needs and willingness to pay guides any paid offering.
   Interest in the free tools alone does not establish paid demand.

## Development priorities

Establish a reliable complete workflow before speculative optimization.
These are priorities, not claims that the capabilities are implemented.

1. Verify model configurations: model revision, quantization, context size,
   serving engine, chat template, and tool-call parser. Check real tool calls,
   edits, and tests, rather than chat responses alone.
2. Use Docker as the initial isolated execution approach. Running the whole
   agent in a container lets its local tool backend execute there. Provide
   the required binaries, runtimes, browser dependencies, and plugins; mount
   the intended workspace and persist sessions and configuration. Verify
   terminal interaction, permissions, service addresses, and tool behavior.
   Host desktop integrations need explicit connections. Full tool parity
   remains unverified; a separate custom sandbox system is not a prerequisite.
3. Recover from connection loss without repeating completed edits or commands.
   Preserve completed tool results and distinguish reconnection from retrying
   work. Give cancellation an explicit outcome.
4. Give developers control over rented compute: readiness, usage, cost
   estimates, deliberate shutdown, and persistent state. State estimates and
   their assumptions separately from measured usage.
5. Bound context and memory use through selective reads, symbol search, and
   bounded tool output. Show which model endpoint receives repository content
   and where logs persist. Make provider fallback explicit.
6. Measure successful coding tasks and time to the next useful agent action.
   Separate network delay, queueing, prompt processing, generation, and tool
   execution. Record repeated runs and variability before claiming a gain.

Ahead-of-demand (AOD) prefetching, engine-level key/value (KV) cache control,
and gRPC/Protobuf streaming are candidate optimizations. File prefetching and
model prefill are different operations. Speculative work needs bounded compute
and memory, cancellation, and priority below active work. Evaluate gains
against the serving engine's existing caching. No latency gain or engine-level
cache-control integration is established by this direction.

## Consequences for development work

- TUI performance and polish work stays in scope as part of the coding workflow.
- Keep the TUI and the local harness free of paid-only hooks.
- Do not start multi-tenant, team access-control, or central audit features
  without a user decision. They belong to the possible paid boundary, and
  the demand test decides whether to build them.
- Demonstration quality matters: features that make a short public demo
  convincing have priority over internal-only refinements of equal cost.
- This vision sets direction. It does not authorize implementation of each
  proposed capability. [The update plan](../specs/product-vision-update-plan.md)
  records verification of this documentation change only.

## Open items

- AFT (Agent File Tools by CortexKit, tree-sitter and LSP-backed file tools)
  is a candidate for symbol-level navigation. It is not integrated: on
  2026-10-19 no repository code calls it. Whether to integrate it, and
  through its JSON-RPC bridge or as a subprocess, is not decided.
- License for new, separately distributed components: not chosen. The
  repository itself is MIT-licensed (upstream copyright, Nous Research).
  Candidates named so far: MIT and Apache 2.0.
- The publication date for the demand test is not set.
- Public naming clearance remains unresolved.
- Docker packaging and launch configuration for the supported Textual TUI
  need verification. Existing Docker files include unsupported Ink build
  steps and gateway defaults; their existence does not prove this workflow.
- AOD policy, cache-control interfaces, streaming transport, and measurable
  performance benefits remain design and benchmark questions.
