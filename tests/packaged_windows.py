"""Exercise the public .cmd launchers from two fresh x64 Windows extractions."""
import argparse
import hashlib
import io
import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from browser_acceptance import EDGE,login

def cmd(root,name,*args,wait=True):
    env=dict(os.environ,PATH=os.environ['SystemRoot']+'\\System32',PYTHONHOME='X:\\absent-python',PYTHONPATH='X:\\absent-libraries')
    process=subprocess.Popen([os.environ['COMSPEC'],'/d','/c',name,*args],cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    if wait:
        output=process.communicate(timeout=30)[0].decode(errors='replace')
        assert process.returncode==0,output
        return output
    return process

def start(root,demo=False):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    proc=cmd(root,'Start Fictional Demo.cmd' if demo else 'Start Folio.cmd','--port',str(port),'--no-browser',wait=False)
    base=f'http://127.0.0.1:{port}'
    for _ in range(160):
        if proc.poll() is not None:raise RuntimeError(proc.stdout.read().decode(errors='replace'))
        try:
            with urllib.request.urlopen(base,timeout=.5) as response:
                if response.status==200:return proc,base
        except OSError:time.sleep(.1)
    raise RuntimeError('Packaged launcher startup timeout')

def stop(root,proc,demo=False):
    cmd(root,'Stop Folio.cmd',*(['--demo'] if demo else []))
    proc.communicate(timeout=25)
    assert proc.returncode==0

def main(package):
    with tempfile.TemporaryDirectory() as tmp:
        first=Path(tmp)/'Folio first';second=Path(tmp)/'Folio second'
        with zipfile.ZipFile(package) as z:
            manifest=json.loads(z.read('FILES.sha256.json'))
            assert set(manifest)==set(z.namelist())-{'FILES.sha256.json'}
            for name,digest in manifest.items():
                assert hashlib.sha256(z.read(name)).hexdigest()==digest
                assert not name.startswith(('data/','demo-data/','backups/','recovery/','.git/'))
            z.extractall(first);z.extractall(second)
        print('PASS package inventory and all payload SHA-256 hashes',flush=True)
        windows=[]
        try:
            real,base=start(first);windows.append((first,real,False))
            demo,demo_url=start(first,True);windows.append((first,demo,True))
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get('FOLIO_BROWSER') or str(EDGE))
                page=browser.new_page()
                page.goto(base)
                expect(page.locator('h1')).to_have_text('Set up your workspace')
                assert (first/'demo-data/demo-access.local').is_file() and not (first/'data/demo-access.local').exists()
                for name,value in dict(username='clean',name='Clean Owner',password='fictional-clean-password',confirm='fictional-clean-password').items():
                    page.locator('[name='+name+']').fill(value)
                page.get_by_role('button',name='Create owner').click()
                login(page,base,'clean','fictional-clean-password')
                form=page.locator('form').filter(has=page.locator('input[name=action][value=client]'))
                form.locator('[name=name]').fill('Rain Desk')
                form.get_by_role('button',name='Add client').click()
                expect(page.locator('h2',has_text='New engagement for Rain Desk')).to_be_visible()
                stop(first,real);windows.remove((first,real,False))
                assert demo.poll() is None
                real,base=start(first);windows.append((first,real,False))
                page.goto(base+'/practice')
                assert 'Rain Desk' in page.locator('main').inner_text()
                print('PASS clean and opt-in demo separation, bundled launch, orderly stop, restart and saved client',flush=True)
                demo_page=browser.new_page()
                passwords=json.loads((first/'demo-data/demo-access.local').read_text())
                login(demo_page,demo_url,'consultant',passwords['consultant'])
                demo_page.goto(demo_url+'/documents/2')
                demo_page.locator('[name=type]').select_option('Handover')
                demo_page.get_by_role('button',name='Finalize customer copy').click()
                expect(demo_page.get_by_role('heading',name='Handover #1')).to_be_visible()
                with demo_page.expect_download() as ev:demo_page.get_by_role('link',name='Export Northline Cooperative handover package').click()
                with zipfile.ZipFile(ev.value.path()) as z:z.extractall(second/'received')
                offline=browser.new_context(offline=True).new_page()
                offline.goto((second/'received/index.html').as_uri())
                offline.locator('li a').first.click()
                expect(offline.locator('main')).to_contain_text('Harbor restart only')
                assert 'SEALED' not in offline.content() and 'Bramwell' not in offline.content()
                print('PASS customer handover opens offline on second extraction without a Folio process',flush=True)
                backup=first/'archives/test.folio'
                def cli(root,*args):
                    subprocess.run([root/'runtime/python.exe',root/'folio.py',*args],cwd=root,check=True,capture_output=True)
                cli(first,'--db',first/'data/folio.sqlite3','backup',backup)
                cli(second,'--db',second/'data/folio.sqlite3','restore',backup)
                restored,recovered_url=start(second);windows.append((second,restored,False))
                other=browser.new_page()
                login(other,recovered_url,'clean','fictional-clean-password')
                other.goto(recovered_url+'/practice')
                assert 'Rain Desk' in other.locator('main').inner_text()
                assert real.poll() is None and demo.poll() is None
                print('PASS restored account and client on independent extraction with both prior instances running',flush=True)
                browser.close()
        finally:
            for root,proc,demo in reversed(windows):
                if proc.poll() is None:stop(root,proc,demo)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('package',type=Path)
    main(p.parse_args().package.resolve())


