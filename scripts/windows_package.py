"""Build an offline x64 distribution from checked source and pinned binary inputs."""
import argparse
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path
from shutil import copyfile

ROOT=Path(__file__).resolve().parents[1]
RUNTIME_SHA='d1f04d990aee1253d8569e8e5104e30fa9f5fa830899f14843448872d936a2cf'
TOP=('AGENTS.md','folio.py','launcher.py','README.md','START-HERE.md','CONTRIBUTING.md','LICENSE.proposed','CHANGELOG.md','requirements.txt','requirements-test.txt','folio.example.toml','Start Folio.cmd','Stop Folio.cmd','Start Fictional Demo.cmd','Backup Folio.cmd','Restore Folio Copy.cmd')
TYPES={'folio':{'.py','.sql','.css','.js','.html'},'docs':{'.md'},'starters':{'.md'},'tests':{'.py'},'scripts':{'.py','.json'}}

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def build(output,embedded,wheels):
    if sha(embedded)!=RUNTIME_SHA:raise ValueError('Unexpected Python runtime checksum.')
    locked=json.loads((ROOT/'scripts/wheel-lock.json').read_text())
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for name in TOP:copyfile(ROOT/name,root/name)
        for folder,extensions in TYPES.items():
            for p in (ROOT/folder).rglob('*'):
                if p.is_file() and p.suffix in extensions and '__pycache__' not in p.parts:
                    dest=root/p.relative_to(ROOT)
                    dest.parent.mkdir(exist_ok=True,parents=True)
                    copyfile(p,dest)
        runtime=root/'runtime'
        with zipfile.ZipFile(embedded) as z:z.extractall(runtime)
        (runtime/'python313._pth').write_text('python313.zip\n.\n..\npackages\n',encoding='ascii')
        for name,digest in locked.items():
            path=wheels/name
            if sha(path)!=digest:raise ValueError('Unexpected wheel: '+name)
            with zipfile.ZipFile(path) as z:z.extractall(runtime/'packages')
        manifest={p.relative_to(root).as_posix():sha(p) for p in sorted(root.rglob('*')) if p.is_file()}
        (root/'FILES.sha256.json').write_text(json.dumps(manifest,indent=2))
        with zipfile.ZipFile(output,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for p in sorted(root.rglob('*')):
                if p.is_file():z.write(p,p.relative_to(root))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('output',type=Path)
    p.add_argument('embedded',type=Path)
    p.add_argument('wheels',type=Path)
    a=p.parse_args()
    build(a.output,a.embedded,a.wheels)

