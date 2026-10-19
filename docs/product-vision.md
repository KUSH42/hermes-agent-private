# Product vision

Status: adopted by the user on 2026-10-19. This document owns the product
direction for hermes-agent. Change it only with explicit user approval.

Rift is the working name, subject to change; Hermes Agent is upstream.

## Summary

hermes-agent is an AI developer environment and coding-agent harness, not a
general agent framework. It gives coding agents fast native tools to search,
navigate, edit, and diff large codebases with few tokens, on a local model
pipeline. The terminal UI (TUI) and the local harness are the open, free part
of the project. Their purpose is visibility and inbound interest, not sales. The
paid value, if a market exists, is production-grade operation of the same
agent architecture: scale, security, and audit. Demand must be tested before
any paid product is built.

## Decisions

1. The TUI and the local harness are the funnel, not the product. Polish and
   speed (layout, streaming, animation, rendering) attract developers. They
   are not a moat, and no buyer pays for them alone.
2. The TUI and the local harness stay open source under a permissive license.
   Do not split them into free and paid parts at this stage. Do not add
   license checks, feature gates, or proprietary layers to them.
3. Glue layers that a user can rebuild in a short time, such as a gRPC
   protocol layer between components, are not a paid boundary.
4. The free tier is the best local workstation for AI coding: the TUI, the
   local harness, a local model server (for example vLLM), and native tools
   (`rg`, `fd`, `fzf`, `bat`, `jq`, `delta`; `docs/native-tools-concept.md`
   owns how product code runs them). The product value is token-efficient
   code navigation: an agent must not read whole files to change one line.
5. The possible paid boundary is production problems that a weekend project
   does not solve:
   - Multi-tenant orchestration at scale: many concurrent agents across a
     cluster, with no deadlocks and with controlled compute cost.
   - Security, access control, and audit logs: a record of which binary an
     agent ran and which data it changed, and prevention of destructive
     commands.
   - A team or cloud sandbox: several developers on one shared repository,
     with session isolation, sandboxed and containerized execution of the
     native tools and shell, and central token and usage logs.
   The paid offer is deployment, security, and scale of this architecture in
   production clusters, as a closed team tier or as consulting.
6. Test demand before building a paid tier. The test is:
   1. Publish the code on GitHub.
   2. Record a short coding demonstration, not a chat demonstration: the
      agent searches a large repository with native tools, finds symbols,
      makes a change, and shows the diff in the streaming TUI.
   3. Post it in developer communities (for example r/LocalLLaMA or X).
   4. Add a call to action that collects contacts from teams with
      local-agent latency or scale problems.
   Inbound requests from companies are the signal that a market exists. No
   inbound requests means: do not build the paid tier.

## Consequences for development work

- TUI performance and polish work stays in scope. It is funnel value.
- Keep the TUI and the local harness free of paid-only hooks.
- Do not start multi-tenant, access-control, or audit features without a
  user decision. They belong to the paid boundary, and the demand test
  decides whether to build them.
- Demonstration quality matters: features that make a short public demo
  convincing have priority over internal-only refinements of equal cost.

## Open items

- AFT (Agent File Tools by CortexKit, tree-sitter and LSP-backed file tools)
  is a candidate for symbol-level navigation. It is not integrated: on
  2026-10-19 no repository code calls it. Whether to integrate it, and
  through its JSON-RPC bridge or as a subprocess, is not decided.
- License for new, separately distributed components: not chosen. The
  repository itself is MIT-licensed (upstream copyright, Nous Research).
  Candidates named so far: MIT and Apache 2.0.
- The publication date for the demand test is not set.
