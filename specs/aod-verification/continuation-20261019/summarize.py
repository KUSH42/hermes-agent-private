"""Reconcile the approved continuation with the retained AOD reference."""

from collections import Counter
import json
from pathlib import Path
import xml.etree.ElementTree as ET


OUT = Path(__file__).resolve().parent
PREVIOUS = OUT.parent / "serial-20261019"
REFERENCE = OUT.parent / "renewal-20261019"
files = json.loads((REFERENCE / "final-command.json").read_text())["files"]
reference = json.loads((REFERENCE / "final-comparison.json").read_text())["reference"]
reference.update(json.loads((OUT / "supplemental-reference.json").read_text()))
records = json.loads((OUT / "results.json").read_text())
previous = json.loads((PREVIOUS / "results.json").read_text())[:15]
results = {}
evidence_reads = []
watchdogs = []


def read_cases(path, file):
    evidence_reads.append(str(path.relative_to(OUT.parent)))
    module = file[:-3].replace("/", ".")
    for case in ET.parse(path).iter("testcase"):
        classname = case.get("classname", "")
        if path.name == "import-final.xml" and classname != module and not classname.startswith(module + "."):
            continue
        suffix = classname.removeprefix(module).lstrip(".")
        node = file + "::" + (suffix.replace(".", "::") + "::" if suffix else "") + case.get("name", "")
        child = next((c for c in case if c.tag in ("failure", "error", "skipped")), None)
        status = {"failure": "failed", "error": "error", "skipped": "skipped"}.get(child.tag, "passed") if child is not None else "passed"
        results[node] = dict(status=status, message=child.get("message", "") if child is not None else "")


completed_files = []
for directory, entries in ((PREVIOUS, previous), (OUT, records)):
    for record in entries:
        file = record["file"]
        index = files.index(file) + 1
        stem = f"{index:02d}-{Path(file).stem}"
        path = directory / (stem + ".xml")
        if index == 32:
            path = OUT / "spacing-final.xml"
        if path.exists():
            read_cases(path, file)
            completed_files.append(file)
        for path in sorted((directory / stem).glob("*.jsonl")):
            evidence_reads.append(str(path.relative_to(OUT.parent)))
            for line in path.read_text().splitlines():
                event = json.loads(line)
                if event["event"] == "watchdog":
                    watchdogs.append(event["nodeid"])

read_cases(OUT / "import-final.xml", files[15])
completed_files.append(files[15])
failures = {node: result for node, result in results.items() if result["status"] in ("failed", "error")}
new = {node: dict(current=result, reference=reference.get(node)) for node, result in failures.items()
       if reference.get(node, {}).get("status") not in ("failed", "error")}
missing = [node for node in reference if node.split("::")[0] in completed_files and node not in results]
superseded = [node for node in missing if any(current.startswith(node + "[") for current in results)]
missing = [node for node in missing if node not in superseded]
report = dict(superseded_reference_nodes=superseded, completed_files=len(completed_files), total_files=len(files),
              continuation_files=len(records), counts=dict(Counter(r["status"] for r in results.values())),
              new_failures=new, missing_reference_nodes=missing,
              unverified_files=[file for file in files if file not in completed_files],
              watchdogs=watchdogs, evidence_files_read=evidence_reads, results=results)
(OUT / "comparison.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps({key: value for key, value in report.items() if key not in ("results", "evidence_files_read")}, indent=2))
