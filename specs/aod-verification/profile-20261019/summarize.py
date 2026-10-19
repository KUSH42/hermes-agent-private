"""Combine retained AOD results with the approved capacity continuation."""
from collections import Counter
import json
from pathlib import Path
import xml.etree.ElementTree as ET

OUT = Path(__file__).resolve().parent
PRIOR = OUT.parent / "capacity-20261019"
REFERENCE = OUT.parent / "renewal-20261019"
previous = json.loads((PRIOR / "comparison.json").read_text())
reference = json.loads((REFERENCE / "final-comparison.json").read_text())["reference"]
reference.update(json.loads((OUT.parent / "continuation-20261019" / "supplemental-reference.json").read_text()))
files = json.loads((REFERENCE / "final-command.json").read_text())["files"]
records = json.loads((OUT / "results.json").read_text())
results = previous["results"].copy()
evidence = [str(PRIOR / "comparison.json")]
watchdogs = previous["watchdogs"].copy()


def read_cases(path, file):
    evidence.append(str(path.relative_to(OUT.parent)))
    module = file[:-3].replace("/", ".")
    for case in ET.parse(path).iter("testcase"):
        classname = case.get("classname", "")
        if classname != module and not classname.startswith(module + "."):
            continue
        suffix = classname.removeprefix(module).lstrip(".")
        node = file + "::" + (suffix.replace(".", "::") + "::" if suffix else "") + case.get("name", "")
        child = next((child for child in case if child.tag in ("failure", "error", "skipped")), None)
        status = {"failure": "failed", "error": "error", "skipped": "skipped"}.get(child.tag, "passed") if child is not None else "passed"
        results[node] = dict(status=status, message=child.get("message", "") if child is not None else "")


results = {node: value for node, value in results.items() if node.split("::")[0] not in files[72:]}
completed = files[:72].copy()
for record in records:
    file = record["file"]
    stem = f"{files.index(file) + 1:02d}-{Path(file).stem}"
    path = OUT / (stem + ".xml")
    if path.exists():
        read_cases(path, file)
        completed.append(file)
    for path in sorted((OUT / stem).glob("*.jsonl")):
        evidence.append(str(path.relative_to(OUT.parent)))
        for line in path.read_text().splitlines():
            event = json.loads(line)
            if event["event"] == "watchdog":
                watchdogs.append(event["nodeid"])

failures = {node: result for node, result in results.items() if result["status"] in ("failed", "error")}
new = {node: dict(current=result, reference=reference.get(node)) for node, result in failures.items()
       if reference.get(node, {}).get("status") not in ("failed", "error")}
missing = [node for node in reference if node.split("::")[0] in completed and node not in results]
superseded = [node for node in missing if any(current.startswith(node + "[") for current in results)]
missing = [node for node in missing if node not in superseded]
report = dict(completed_files=len(completed), total_files=len(files),
    resumed_files=len(records), counts=dict(Counter(result["status"] for result in results.values())),
    new_failures=new, missing_reference_nodes=missing, superseded_reference_nodes=superseded,
    unverified_files=[file for file in files if file not in completed], watchdogs=watchdogs,
    evidence_files_read=evidence, results=results)
(OUT / "comparison.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps({key: value for key, value in report.items() if key not in ("results", "evidence_files_read")}, indent=2))
