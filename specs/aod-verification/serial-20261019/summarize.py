"""Compare serial AOD results with the recorded reference by test identity."""
from collections import Counter
import json
from pathlib import Path
import xml.etree.ElementTree as ET

OUT = Path(__file__).resolve().parent
PRIOR = OUT.parent / 'renewal-20261019'
reference = json.loads((PRIOR / 'final-comparison.json').read_text())['reference']
records = json.loads((OUT / 'results.json').read_text())
results = {}
missing_xml = []
watchdogs = []
for index, record in enumerate(records, 1):
    stem = f'{index:02d}-{Path(record["file"]).stem}'
    path = OUT / (stem + '.xml')
    if not path.exists():
        missing_xml.append(record['file'])
        continue
    module = record['file'][:-3].replace('/', '.')
    for case in ET.parse(path).iter('testcase'):
        classname = case.get('classname', '')
        suffix = classname.removeprefix(module).lstrip('.')
        node = record['file'] + '::' + (suffix.replace('.', '::') + '::' if suffix else '') + case.get('name', '')
        child = next((c for c in case if c.tag in ('failure', 'error', 'skipped')), None)
        status = {'failure': 'failed', 'error': 'error', 'skipped': 'skipped'}.get(child.tag, 'passed') if child is not None else 'passed'
        results[node] = dict(status=status, message=child.get('message', '') if child is not None else '')
    for journal in (OUT / stem).glob('*.jsonl'):
        for line in journal.read_text().splitlines():
            event = json.loads(line)
            if event['event'] == 'watchdog':
                watchdogs.append(event['nodeid'])
failures = {n: r for n, r in results.items() if r['status'] in ('failed', 'error')}
new = {n: dict(current=r, reference=reference.get(n)) for n, r in failures.items()
       if reference.get(n, {}).get('status') not in ('failed', 'error')}
completed = {r['file'] for r in records}
missing = [n for n in reference if n.split('::')[0] in completed and n not in results]
report = dict(completed_files=len(records), total_files=82,
              counts=dict(Counter(r['status'] for r in results.values())),
              new_failures=new, missing_xml=missing_xml, missing_reference_nodes=missing,
              watchdogs=watchdogs, results=results)
(OUT / 'comparison.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({k:v for k,v in report.items() if k != 'results'}, indent=2))
