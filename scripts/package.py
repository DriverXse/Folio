"""Create a clean source or runnable release ZIP without installation data."""
import argparse
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
FILES={'AGENTS.md','.gitignore','folio.py','README.md','START-HERE.md','CONTRIBUTING.md','LICENSE.proposed','BUILD.md','requirements.txt','requirements-test.txt','folio.example.toml','Start-Folio.ps1'}
DIRS={'folio','scripts','tests','starters','docs'}
def package(target,wheels=None):
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as archive:
        for p in sorted(ROOT.rglob('*')):
            rel=p.relative_to(ROOT)
            if not p.is_file() or '__pycache__' in rel.parts: continue
            if str(rel) in FILES or rel.parts[0] in DIRS:
                archive.write(p,rel)
        if wheels:
            for wheel in sorted(Path(wheels).glob('*.whl')):
                archive.write(wheel,'wheels/'+wheel.name)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('target')
    parser.add_argument('--wheels')
    args=parser.parse_args()
    package(args.target,args.wheels)
