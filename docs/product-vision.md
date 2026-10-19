# Product vision

Status: adopted by the user on 2026-10-19. This document owns the product
direction for hermes-agent. Change it only with explicit user approval.

## Summary

The terminal UI (TUI) and the local harness are the open, free part of the
project. Their purpose is visibility and inbound interest, not sales. The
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
4. The free tier is the best local developer environment: the TUI plus a
   local model server (for example vLLM).
5. The possible paid boundary is production problems that a weekend project
   does not solve:
   - Multi-tenant orchestration at scale: many concurrent agents across a
     cluster, with no deadlocks and with controlled compute cost.
   - Security, access control, and audit logs: a record of which binary an
     agent ran and which data it changed, and prevention of destructive
     commands.
   The paid offer is deployment, security, and scale of this architecture in
   production clusters, as a product tier or as consulting.
6. Test demand before building a paid tier. The test is:
   1. Publish the code on GitHub.
   2. Record a short demonstration of streaming and native execution.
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

- License for new, separately distributed components: not chosen. The
  repository itself is MIT-licensed (upstream copyright, Nous Research).
  Candidates named so far: MIT and Apache 2.0.
- The publication date and demo content for the demand test are not set.
