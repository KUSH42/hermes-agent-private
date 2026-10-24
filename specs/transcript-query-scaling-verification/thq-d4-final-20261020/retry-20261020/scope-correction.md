# Hermes scope correction

At `2026-10-20T08:30:36Z`, the task applies the runner's resource ceilings
to its Hermes scope. Tmux starts Hermes in a separate `tmux-spawn` scope,
so the runner's cgroup ceilings do not cover the complete terminal session.
The process retains nice 15 and idle I/O priority throughout. Before this
correction, the Hermes CPU, memory, and swap ceilings are unverified.
This run provides no new latency or memory benchmark evidence.

Command:

```bash
systemctl --user set-property --runtime tmux-spawn-8231b4a8-f4c2-4143-afc0-1a45a8844b5d.scope CPUQuota=200% MemoryMax=6G MemorySwapMax=0
```

Read-back result:

```text
CPUQuotaPerSecUSec=2s
MemoryMax=6442450944
MemorySwapMax=0
ActiveState=active
```

Only the scope created by this retry changes. No shared tmux configuration
changes. The strict log gate remains unchanged.
