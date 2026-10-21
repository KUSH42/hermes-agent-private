"""Run serial startup checks after verifying desktop resource limits."""

from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
SOURCES = (
    "tools/mcp_tool.py", "cli.py", "hermes_cli/main.py", "hermes_cli/tool_readiness.py",
    "hermes_cli/tui/app.py", "hermes_cli/tui/services/commands.py",
    "hermes_cli/tui/services/keys.py", "hermes_cli/tui/services/sessions.py",
    "hermes_cli/tui/widgets/status_bar.py", "hermes_cli/banner.py",
    "hermes_cli/tui/_banner_data_cache.py", "scripts/run_tests.sh",
    "specs/session-presentation-verification/startup/run.py",
)


def hashes(targets=()):
    sources = sorted({target.split("::")[0] for target in targets} | set(SOURCES))
    return {path: hashlib.sha256((REPO / path).read_bytes()).hexdigest()
            for path in sources if (REPO / path).is_file()}


def limits():
    group = next(line.split(":", 2)[2] for line in
                 Path("/proc/self/cgroup").read_text(encoding="utf-8").splitlines()
                 if line.startswith("0::"))
    boundary = Path("/sys/fs/cgroup") / group.lstrip("/")
    limits = {name: (boundary / name).read_text().strip() for name in
              ("cpu.max", "memory.max", "memory.swap.max")}
    limits.update(nice=os.getpriority(os.PRIO_PROCESS, 0), io=subprocess.check_output(
        ["ionice", "-p", str(os.getpid())], text=True).strip())
    assert limits == {"cpu.max": "200000 100000", "memory.max": str(6 * 1024**3),
                      "memory.swap.max": "0", "nice": 15, "io": "idle"}, limits
    return limits, boundary


def main():
    resources, boundary = limits()
    targets = sys.argv[2:]
    def timestamp():
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    out = ROOT / sys.argv[1]
    out.mkdir(exist_ok=False)
    record = dict(started_at=timestamp(), limits=resources, source_hashes=hashes(targets),
                  revision=subprocess.check_output(["git", "rev-parse", "HEAD"],
                                                   text=True).strip(),
                  environment=dict(python=sys.version, platform=platform.platform(),
                                   mcp=version("mcp"), textual=version("textual")),
                  runs=[])
    env = dict(os.environ, HERMES_TEST_WORKERS="1")
    env.pop("HERMES_TEST_TIMEOUT_SECONDS", None)
    for index, target in enumerate(targets):
        command = ["scripts/run_tests.sh", "-n", "0", "-q", "--tb=short", "-rA",
                   "-p", "no:cacheprovider", "--junitxml=" + str(out / f"{index}.xml"),
                   target]
        with (out / f"{index}.log").open("w", encoding="utf-8") as log:
            result = subprocess.run(command, cwd=REPO, env=env, stdout=log,
                                    stderr=subprocess.STDOUT)
        record["runs"].append(dict(command=command, returncode=result.returncode))
        (out / "command.json").write_text(json.dumps(record, indent=2) + "\n")
        print(f"{target}: exit {result.returncode}", flush=True)
    record.update(ended_at=timestamp(), source_hashes_after=hashes(targets),
                  memory_events=(boundary / "memory.events").read_text())
    (out / "command.json").write_text(json.dumps(record, indent=2) + "\n")
    return int(any(run["returncode"] for run in record["runs"]))


if __name__ == "__main__":
    sys.exit(main())
