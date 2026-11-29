"""Open the rolled-back fictional database with the actual archived v1 source."""
import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def check(baseline):
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)
        prior=root/'v1'
        with zipfile.ZipFile(baseline) as z:z.extractall(prior)
        old=root/'original.db'
        copy=root/'candidate.db'
        backup=root/'pre-update.folio'
        rollback=root/'rolled-back.db'
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
        def run(cwd,*args):
            return subprocess.run([sys.executable,*args],cwd=cwd,env=env,check=True,capture_output=True,text=True)
        run(prior,'folio.py','--db',old,'demo')
        digest=hashlib.sha256(old.read_bytes()).hexdigest()
        run(ROOT,'folio.py','--db',old,'backup',backup)
        run(ROOT,'folio.py','--db',copy,'restore',backup)
        run(ROOT,'folio.py','--db',copy,'init')
        run(ROOT,'folio.py','--db',rollback,'restore',backup)
        script="""import json,sys
from folio import create_app
from folio.store import connect
from pathlib import Path
path=Path(sys.argv[1])
app=create_app(path)
client=app.test_client()
client.get('/login')
with client.session_transaction() as s: csrf=s['csrf']
password=json.loads((path.parent/'demo-access.local').read_text())['northline']
assert client.post('/login',data={'username':'northline','password':password,'_csrf':csrf}).status_code==302
doc=client.get('/api/e/2/report?type=Handover&format=json').json
assert doc['sections']['Client acceptance'][0]['Accepted scope or decision']=='Harbor restart only'
with connect(path) as db:assert db.execute('PRAGMA user_version').fetchone()[0]==1
"""
        run(prior,'-c',script,rollback)
        assert hashlib.sha256(old.read_bytes()).hexdigest()==digest
        print('PASS original v1 source, fictional migration to v5, pre-update restore and client handover in v1')
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('baseline',type=Path)
    check(parser.parse_args().baseline.resolve())

