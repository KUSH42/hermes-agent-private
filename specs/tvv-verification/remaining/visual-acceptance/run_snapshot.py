import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone

def utc(): return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
root=Path.cwd()
output=Path(sys.argv[1]); output.mkdir(parents=True,exist_ok=False)
command=sys.argv[2:]
def alias(value): return str(value).replace(str(root),'<repo>').replace(str(Path.home()),'<HOME>')
def git(*args): return subprocess.check_output(['git',*args])
def save(path,data): (output/path).write_text(json.dumps(data,indent=2)+'\n')
revision=git('rev-parse','HEAD').decode().strip()
with (output/'base.tar.gz').open('wb') as stream: subprocess.run(['git','archive','--format=tar.gz',revision],stdout=stream,check=True)
(output/'worktree.patch').write_bytes(git('diff','HEAD','--binary'))
tracked=[p for p in git('ls-files','-z').decode().split('\0') if p.endswith('.py') and (root/p).is_file()]
new=[p for p in git('ls-files','--others','--exclude-standard','-z').decode().split('\0') if p.endswith('.py') and ('resize' in p or 'visual' in p)]
for name in new:
 p=output/'untracked'/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes((root/name).read_bytes())
def hashes(): return {p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in tracked+new}
before=hashes(); save('source-hashes-before.json',before)
packages=[]; local=[]
for dist in importlib.metadata.distributions():
 row=dict(name=dist.metadata['Name'],version=dist.version)
 direct=dist.read_text('direct_url.json')
 if direct:
  direct=json.loads(direct); row['direct_url']=json.loads(alias(json.dumps(direct)))
  if direct.get('url','').startswith('file:'):
   from urllib.parse import urlparse,unquote
   path=Path(unquote(urlparse(direct['url']).path))
   if path.is_dir() and path.resolve()!=root.resolve():
    key='local-'+str(len(local)+1)
    probe=subprocess.run(['git','-C',str(path),'rev-parse','--show-toplevel'],capture_output=True,text=True)
    if probe.returncode==0:
     source=Path(probe.stdout.strip()); rev=subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD']).decode().strip()
     with (output/(key+'.tar.gz')).open('wb') as stream: subprocess.run(['git','-C',str(source),'archive','--format=tar.gz',rev],stdout=stream,check=True)
     (output/(key+'.patch')).write_bytes(subprocess.check_output(['git','-C',str(source),'diff','HEAD','--binary']))
     local.append(dict(name=row['name'],revision=rev,source=key+'.tar.gz',patch=key+'.patch'))
    else:
     import tarfile
     with tarfile.open(output/(key+'.tar.gz'),'w:gz') as archive: archive.add(path,arcname=key)
     local.append(dict(name=row['name'],source=key+'.tar.gz'))
 packages.append(row)
environment=dict(python=platform.python_version(),textual=importlib.metadata.version('textual'),platform=platform.platform(),executable=alias(sys.executable),module_paths={n:alias(__import__(n,fromlist=['__file__']).__file__) for n in ['textual','pytest','hermes_cli.tui.transcript.window']},packages=sorted(packages,key=lambda x:x['name'].lower()),local_dependencies=local)
save('environment.json',environment)
manifest=dict(revision=revision,cwd='<repo>',command=command,synthetic_fixture='test_transcript_frame_continuity; no provider calls',environment='environment.json',environment_sha256=hashlib.sha256((output/'environment.json').read_bytes()).hexdigest(),runtime_source='base.tar.gz plus worktree.patch and untracked/',harness='same snapshot; tests/tui/test_transcript_frame_continuity.py and specs/tvv-verification/terminal_probe.py',started=utc(),settings={k:alias(v) for k,v in os.environ.items() if k in ['TVV_TRACE_DIR','HERMES_TEST_WORKERS','TZ','LANG','PYTHONHASHSEED','PYTHONPATH']})
save('manifest.json',manifest)
started=time.monotonic()
with (output/'execution.log').open('w') as log: result=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT)
save('source-hashes-after.json',hashes())
save('execution.json',dict(started=manifest['started'],finished=utc(),elapsed_seconds=time.monotonic()-started,exit_status=result.returncode,unchanged_sources=before==hashes()))
print(json.dumps(dict(run=str(output),exit_status=result.returncode)))
raise SystemExit(result.returncode)
