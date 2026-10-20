"""Run the existing focused benchmark after verifying its resource boundaries."""

import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
MODE = sys.argv[1]
assert MODE in {"baseline", "callbacks", "detailed", "sampled"}, MODE
OUT = ROOT / MODE
OUT.mkdir(exist_ok=False)
cgroup = next(line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
              if line.startswith("0::"))
boundary = Path("/sys/fs/cgroup") / cgroup.lstrip("/")
limits = {name: (boundary / name).read_text().strip()
          for name in ("cpu.max", "memory.max", "memory.swap.max")}
limits["nice"] = os.getpriority(os.PRIO_PROCESS, 0)
limits["io"] = subprocess.check_output(["ionice", "-p", str(os.getpid())], text=True).strip()
assert limits["cpu.max"] == "200000 100000", limits
assert limits["memory.max"] == str(6 * 1024 ** 3), limits
assert limits["memory.swap.max"] == "0", limits
assert limits["nice"] == 15, limits
assert limits["io"] == "idle", limits
(OUT / "resources.json").write_text(json.dumps(limits, indent=2) + "\n")
env = os.environ.copy()
env.update(HERMES_TEST_WORKERS="1", HERMES_HISTORY_BENCHMARK="1",
           HERMES_TEST_TIMEOUT_SECONDS="600", HERMES_HISTORY_BENCHMARK_RESULTS=str(OUT / "resources"))
if MODE != "baseline":
    env["PYTHONPATH"] = str(ROOT.parent / "thq-d8-20261020" / "probes")
    env["PYTEST_PLUGINS"] = "gap_units"
    env["GAP_UNITS_OUT"] = str(OUT / "gaps.json")
    if MODE == "detailed":
        env["PYTHONPATH"] = str(ROOT) + os.pathsep + env["PYTHONPATH"]
        env["PYTEST_PLUGINS"] = "detail_units"
    if MODE == "sampled":
        env.update(GAP_SAMPLER="1", GAP_DEEP="8")
command = ["scripts/run_tests.sh", "-n", "0", "--tb=short", "-q", "-rA", "--timeout=600",
           "-p", "no:cacheprovider", "--junitxml=" + str(OUT / "resources.xml"),
           "tests/tui/test_transcript_resources.py::"
           "test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash-timing]"]
record = dict(command=command, mode=MODE,
              started_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
              revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip())
(OUT / "command.json").write_text(json.dumps(record, indent=2) + "\n")
with (OUT / "resources.log").open("w") as log:
    completed = subprocess.run(command, cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
record.update(returncode=completed.returncode,
              ended_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
              memory_events=(boundary / "memory.events").read_text(),
              cpu_stat=(boundary / "cpu.stat").read_text())
(OUT / "command.json").write_text(json.dumps(record, indent=2) + "\n")
print(json.dumps(record), flush=True)
sys.exit(completed.returncode)
