"""Exercise a disposable installation in Edge or Chromium and print actual PDFs."""
import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
from pypdf import PdfReader

ROOT=Path(__file__).resolve().parents[1]
EDGE=Path(os.environ.get('ProgramFiles(x86)','C:/Program Files (x86)'))/'Microsoft/Edge/Application/msedge.exe'

def login(page,base,name,password):
    page.goto(base+'/login')
    page.get_by_label('Username').fill(name)
    page.get_by_label('Password').fill(password)
    page.get_by_role('button',name='Sign in').click()
    page.wait_for_url(lambda u:'/login' not in u)

def launch(db,port):
    process=subprocess.Popen([sys.executable,str(ROOT/'folio.py'),'--db',str(db),'serve','--port',str(port)],cwd=ROOT,stdout=subprocess.DEVNULL)
    base=f'http://127.0.0.1:{port}'
    for _ in range(100):
        if process.poll() is not None:raise RuntimeError('Folio exited during startup.')
        try:
            with urllib.request.urlopen(base+'/login',timeout=1) as r:
                if r.status==200:return process,base
        except OSError:time.sleep(.1)
    process.terminate()
    process.wait()
    raise RuntimeError('Folio startup timed out.')

def no_overflow(page):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),page.url

def main(out):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        db=Path(tmp)/'folio.sqlite3'
        subprocess.run([sys.executable,str(ROOT/'folio.py'),'--db',str(db),'demo'],check=True,capture_output=True)
        passwords=json.loads((db.parent/'demo-access.local').read_text())
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        process,base=launch(db,port)
        try:
            with sync_playwright() as pw:
                binary=os.getenv('FOLIO_BROWSER') or (str(EDGE) if EDGE.exists() else None)
                browser=pw.chromium.launch(executable_path=binary)
                ctx=browser.new_context(viewport={'width':1280,'height':900})
                page=ctx.new_page()
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                login(page,base,'consultant',passwords['consultant'])
                expect(page.get_by_role('heading',name='Support workflow review')).to_be_visible()
                page.screenshot(path=out/'desktop.png')
                no_overflow(page)
                page.set_viewport_size({'width':360,'height':800})
                page.screenshot(path=out/'mobile.png',full_page=True)
                no_overflow(page)
                expect(page.locator('.mobilebar').get_by_text('Preview report')).to_be_in_viewport()
                page.locator('.mobilebar').get_by_text('Log work').click()
                expect(page.locator('h1')).to_have_text('Support workflow review')
                for key,val in dict(summary='Checked the sample ticket route',routine='Escalation',location='Service desk',occurred='2026-11-28T14:15',zone='America/New_York',active='20',waiting='5',next='Hand the queue to Alex Reed',private_note='BROWSER-RESTRICTED',reference='https://bramwell.example.invalid/sample').items():
                    page.locator(f'[name="{key}"]').fill(val)
                expect(page.locator('.feedback')).to_have_text('Unsaved changes')
                ctx.set_offline(True)
                page.get_by_role('button',name='Save work log').click()
                expect(page.locator('.feedback')).to_contain_text('Save unconfirmed')
                expect(page.locator('[name=summary]')).to_have_value('Checked the sample ticket route')
                ctx.set_offline(False)
                page.get_by_role('button',name='Save work log').click()
                expect(page.get_by_text('Checked the sample ticket route',exact=True)).to_be_visible()
                print('PASS mobile work log, connection failure, retry and client context')
                process.terminate()
                process.wait(10)
                process,base=launch(db,port)
                page.reload()
                expect(page.get_by_text('Checked the sample ticket route',exact=True)).to_be_visible()
                print('PASS Folio-only process restart and saved work')
                page.set_viewport_size({'width':1280,'height':900})
                page.get_by_role('link',name='Clients',exact=True).first.click()
                page.get_by_role('searchbox').fill('sample ticket route')
                page.get_by_role('button',name='Search').click()
                expect(page.locator('#hits a')).to_contain_text('Bramwell Works')
                page.goto(base+'/e/2/Overview')
                page.set_viewport_size({'width':360,'height':800})
                no_overflow(page)
                page.goto(base+'/e/2/Setup?form=New+engagement')
                page.get_by_label('Engagement name').fill('A long engagement '+('Northline field services '*8))
                page.get_by_label('Original scope').fill('Verify mobile layout')
                page.get_by_label('Agreed outcome').fill('Readable at narrow widths')
                page.get_by_role('button',name='Create engagement').click()
                expect(page.get_by_text('Add your first step to plan this engagement.')).to_be_visible()
                no_overflow(page)
                print('PASS desktop and 360px layout, long names, 31 steps and blank state')
                owner=browser.new_context()
                staff=owner.new_page()
                login(staff,base,'northline',passwords['northline'])
                staff.goto(base+'/e/2/Work%20log?form=Review+plan')
                for key,value in dict(first='Service restart',second='Inbox coverage',reason='Quarterly review',owner='Jo Finch',due='2027-03-01').items():
                    staff.locator('[name='+key+']').fill(value)
                staff.get_by_role('button',name='Save review plan').click()
                staff.wait_for_url('**/Work%20log')
                staff.goto(base+'/e/2/Work%20log?form=Follow-up')
                staff.locator('[name=plan]').select_option(index=1)
                for key,value in dict(routine='Service restart',baseline='Guide used at handover',current='Ridge guide moved',deputy='Jo Finch',entry='CAL-201',next='Update the ticket reference',owner='Robin Park',due='2027-03-02',criteria='Deputy completes the routine').items():
                    staff.locator('[name='+key+']').fill(value)
                staff.locator('[name=access]').select_option('Stale link')
                staff.get_by_role('button',name='Save follow-up').click()
                staff.wait_for_url('**/Work%20log')
                printed=[]
                for eid,client,other in [(1,'Bramwell Works','Northline Cooperative'),(2,'Northline Cooperative','Bramwell Works')]:
                    for kind in ('Status','Final','Handover','Follow-up'):
                        page.goto(base+f'/e/{eid}/report?type={kind}')
                        assert 'SEALED' not in page.content() and 'example.invalid' not in page.content()
                        file=out/f'client-{eid}-{kind.lower()}.pdf'
                        page.pdf(path=file,prefer_css_page_size=True,print_background=True,display_header_footer=False)
                        reader=PdfReader(file)
                        body=' '.join(p.extract_text() for p in reader.pages)
                        assert client in body and other not in body
                        for excluded in ('SEALED','example.invalid','BROWSER-RESTRICTED','Print / PDF','Log work','Working client'):assert excluded not in body,excluded
                        if eid==2 and kind in ('Handover','Follow-up'):
                            for required in ('Harbor restart only','Jo Finch','Reserve the Ridge','Open'):assert required in body,required
                        if eid==2 and kind=='Follow-up':assert 'Stale link' in body
                        printed.append(f'{file.name} ({len(reader.pages)} pages)')
                page.goto(base+'/e/1/report?audience=Internal&type=Handover')
                page.pdf(path=out/'internal-handover.pdf',prefer_css_page_size=True)
                reader=PdfReader(out/'internal-handover.pdf')
                assert 'BROWSER-RESTRICTED' in ' '.join(p.extract_text() for p in reader.pages)
                print('PASS nine PDFs including restricted internal control:',', '.join(printed))
                operator=browser.new_context()
                op=operator.new_page()
                login(op,base,'operator',passwords['operator'])
                op.goto(base+'/clients')
                expect(op.locator('#workspace')).not_to_contain_text('Bramwell')
                expect(op.locator('#workspace')).not_to_contain_text('Winter inventory')
                for forbidden in ('/e/1/Overview','/e/3/Overview','/e/1/report','/e/3/record/1'):
                    assert op.goto(base+forbidden).status==404
                staff.goto(base+'/e/2/Setup')
                staff.get_by_text('Revoke consultant access',exact=True).click()
                staff.get_by_label('Consultant username').fill('consultant')
                with staff.expect_response(lambda response:response.url.endswith('/api/e/2/revoke') and response.request.method=='POST') as revoked:
                    staff.get_by_role('button',name='Revoke for this engagement').click()
                assert revoked.value.status==200
                expect(staff.locator('details[open]')).to_have_count(0)
                assert page.goto(base+'/e/2/Overview').status==404
                staff.goto(base+'/e/2/report')
                with staff.expect_download() as event:staff.get_by_role('link',name='CSV').click()
                assert 'Northline Cooperative' in Path(event.value.path()).read_text(encoding='utf8')
                assert not errors,errors
                print('PASS client/engagement UI isolation, direct URLs, revocation and client export')
                browser.close()
        finally:
            if process.poll() is None:process.terminate();process.wait(10)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,default=ROOT/'evidence')
    main(parser.parse_args().out.resolve())

