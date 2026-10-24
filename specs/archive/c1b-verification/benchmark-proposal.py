import asyncio
import contextlib
import io
import json
from scripts import benchmark_animation_publication as benchmark
original = benchmark.maximum_rows
benchmark.maximum_rows = lambda reverse=False: original(reverse)[-1:]
output = io.StringIO()
with contextlib.redirect_stdout(output):
    asyncio.run(benchmark.measure())
result = json.loads(output.getvalue())
result['command'] = 'PYTHONPATH=. venv/bin/python /home/xush/.hermes/c1b-verification/benchmark-proposal.py'
result['fixture'] = {'rows':1, 'runs':200, 'logical_bytes':4400, 'geometry':[400,60]}
result['purpose'] = 'Lower-limit proposal only; normative maximum fixture remains failed.'
print(json.dumps(result, indent=2))
