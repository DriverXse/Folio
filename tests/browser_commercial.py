"""Three complete journeys through rendered forms on a private disposable instance."""
import argparse
import csv
import io
import os
import re
import socket
import tempfile
import zipfile
from datetime import date,timedelta
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from pypdf import PdfReader
from browser_acceptance import EDGE, launch, login, no_overflow

TODAY=date.today().isoformat()
VALID=(date.today()+timedelta(days=30)).isoformat()
PASSWORD='fictional-test-owner-only'

def fill(form,**fields):
    for key,value in fields.items():
        item=form.locator('[name="'+key+'"]').first
        tag=item.evaluate('el=>el.tagName')
        if tag=='SELECT':item.select_option(str(value))
        elif item.get_attribute('type')=='checkbox':item.set_checked(bool(value))
        else:item.fill(str(value))

def click(page,form,button_text,**fields):
    fill(form,**fields)
    with page.expect_event('load',timeout=15000):
        form.get_by_role('button',name=button_text,exact=True).click()

def action(page,name):
    return page.locator('form').filter(has=page.locator('input[name=action][value="'+name+'"]')).first

def savefile(page,link,path):
    with page.expect_download() as ev:link.click()
    ev.value.save_as(path)
    return path

def journey(out,package=None):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        if package:
            from packaged_windows import start,stop
            installation=root/'First release'
            with zipfile.ZipFile(package) as z:z.extractall(installation)
            proc,base=start(installation)
        else:proc,base=launch(root/'fiction.db',port)
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get('FOLIO_BROWSER') or str(EDGE))
                ctx=browser.new_context(viewport={'width':1150,'height':820})
                external=[]
                ctx.route('**/*',lambda r: r.continue_() if r.request.url.startswith(base+'/') else (external.append(r.request.url),r.abort())[-1])
                p=ctx.new_page()
                p.set_default_timeout(6000)
                p.goto(base)
                click(p,p.locator('form'),'Create owner',name='Robin Dale',username='owner',password=PASSWORD,confirm=PASSWORD)
                assert p.locator('code').inner_text()
                login(p,base,'owner',PASSWORD)
                click(p,action(p,'profile'),'Save consultant profile',name='Robin Dale',company='Fern Consulting',title='Consultant',company_ref='FC-12')
                clients=['Alder Desk','Birch Sites','Cedar Office']
                for number,(client,model,title) in enumerate(zip(clients,['Hourly','Fixed price','Capped estimate'],['Support intake','Two-site reset','Capped assessment']),1):
                    p.goto(base+'/practice')
                    form=action(p,'client')
                    fill(form,name=client,contact='Sam Field',reference='PO-'+str(number))
                    if number==1:
                        def lose(route):
                            route.fetch(max_redirects=0)
                            route.abort()
                        p.route(base+'/practice',lose,times=1)
                        form.get_by_role('button',name='Add client').click()
                        expect(form.locator('.feedback')).to_contain_text('unconfirmed')
                    click(p,form,'Add client')
                    client_url=p.url
                    if number==1:
                        click(p,action(p,'inquiry'),'Save inquiry',title=title,next='Map support channels',due=TODAY,status='New')
                        p.get_by_text(title,exact=True).first.click()
                        p.get_by_role('link',name='Prepare proposal').click()
                        expect(action(p,'quote').locator('[name=name]')).to_have_value(title)
                    qform=action(p,'quote')
                    fields=dict(name=title,scope='Review the agreed routine',outcome='A tested handover',criteria='Operator follows the guide',model=model,currency='USD',valid_until=VALID,line1='Kickoff milestone' if number==2 else 'Consulting',qty1='1',rate1='100')
                    if number==3:fields.update(cap='100',cap_expenses=True)
                    click(p,qform,'Save proposal draft',**fields)
                    if number==1:
                        click(p,p.locator('form').first,'Record decline')
                        p.get_by_role('link',name='Revise proposal').click()
                        expect(action(p,'quote').locator('[name=scope]')).to_have_value(fields['scope'])
                        click(p,action(p,'quote'),'Save proposal draft',valid_until=VALID)
                    proposal=p.url
                    savefile(p,p.get_by_role('link',name='Download PDF'),out/f'{number}-proposal.pdf')
                    click(p,p.locator('form').first,'Record acceptance',acceptance='PO-'+str(number),accepted_date=TODAY,method='Purchase order')
                    if number==3:
                        convert=p.locator('form').first
                        fill(convert,workflow='blank',start=TODAY,end=TODAY)
                        p.route(proposal,lose,times=1)
                        convert.get_by_role('button',name='Start engagement').click()
                        expect(convert.locator('.feedback')).to_contain_text('unconfirmed')
                    click(p,p.locator('form').first,'Start engagement',workflow='reset' if number==2 else 'blank',start=TODAY,end=VALID if number==2 else TODAY)
                    e=p.url.split('/')[-2]
                    timing=base+'/practice/time/'+e
                    def record(kind,**data):
                        p.goto(base+'/e/'+e+'/Work%20log?form='+kind.replace(' ','+'))
                        click(p,p.locator('form.write'),'Save '+kind.lower(),**data)
                    if number==2:
                        record('Blocker',summary='Ridge access delayed',requested=TODAY,owner='Sam',due=VALID,ticket='R-12',impact='Ridge test delayed',mitigation='Advance Harbor work',continuing='Harbor verification',escalation='Site lead',state='Open')
                        p.goto(base+'/access/'+e)
                        p.get_by_text('Create a local staff account',exact=True).click()
                        click(p,action(p,'create'),'Save access',username='birch',name='Sam Field',password=PASSWORD,role='Client owner')
                        staff=browser.new_context().new_page()
                        login(staff,base,'birch',PASSWORD)
                        def client_record(kind,**data):
                            staff.goto(base+'/e/'+e+'/Work%20log?form='+kind.replace(' ','+'))
                            click(staff,staff.locator('form.write'),'Save '+kind.lower(),**data)
                        client_record('Decision',summary='Approve revised access window',state='Approved')
                        p.goto(base+'/e/'+e+'/Work%20log?form=Agreement+change')
                        f=p.locator('form.write')
                        f.locator('[name=decision]').select_option(index=1)
                        click(p,f,'Save agreement change',summary='Move Ridge window',reason='Late access',schedule=VALID,reference_id='PO-2',cost='0')
                        client_record('Condition',summary='Ridge live test remains',location='Ridge',owner='Sam Field',due=VALID,criteria='Independent live pass',next='Reserve the window')
                        client_record('Verification',routine='Restart',location='Harbor',operator='Operator',method='Live test',result='Passed',expected='Ready',observed='Ready',source='H-12',assistance='Independent')
                        client_record('Verification',routine='Restart',location='Ridge',operator='Deputy',method='Walkthrough',result='Discussed',expected='Ready',observed='Walkthrough only',source='R-12',assistance='Assisted')
                        staff.goto(base+'/e/'+e+'/Work%20log?form=Acceptance')
                        f=staff.locator('form.write')
                        f.locator('[name=verification]').select_option(index=2)
                        f.locator('[name=condition]').select_option(index=1)
                        click(staff,f,'Save acceptance',summary='Harbor accepted; Ridge live test pending',state='Accepted with conditions')
                    record('Work log',summary='Traced support intake',routine='Intake',location='Desk',occurred=TODAY+'T09:00',zone='UTC',active='60',waiting='20',charge='60',private_note='PRIVATE-INDEX-42')
                    if number==1:
                        record('Verification',routine='Sample ticket routing',location='Desk',operator='Deputy',method='Live test',result='Passed',expected='Route to lead',observed='Routed to lead',source='A-12',assistance='Independent')
                        p.goto(timing)
                        expense=action(p,'record')
                        fill(expense,kind='Expense',date=TODAY,label='Transit',cost='8',billable=True)
                        expense.get_by_role('button',name='Save entry').click()
                        expect(expense.locator('.feedback')).to_contain_text('approved expense reference')
                        expect(expense.locator('[name=cost]')).to_have_value('8')
                        click(p,action(p,'record'),'Save entry',kind='Expense',date=TODAY,label='Transit',cost='8',approval='PO-1',billable=True)
                    p.goto(timing)
                    f=action(p,'bill')
                    fill(f,first=TODAY,last=TODAY)
                    f.get_by_role('button',name='Preview statement').click()
                    expect(p.locator('h1')).to_have_text('Review billing statement')
                    if number==3:
                        p.route(timing,lose,times=1)
                        p.get_by_role('button',name='Save statement').click()
                        expect(p.locator('.feedback')).to_contain_text('unconfirmed')
                    click(p,p.locator('form'),'Save statement')
                    statement=p.url
                    pdf=savefile(p,p.get_by_role('link',name='Download PDF'),out/f'{number}-statement.pdf')
                    text=' '.join(page.extract_text() for page in PdfReader(pdf).pages)
                    assert all(t in text for t in [client,'Fern Consulting','108.00' if number==1 else '100.00'])
                    data=savefile(p,p.get_by_role('link',name='CSV',exact=True),out/f'{number}-statement.csv').read_text()
                    assert 'PRIVATE' not in data and all(c not in data for c in clients if c!=client)
                    if number==3:
                        p.get_by_text('Record linked correction',exact=True).click()
                        click(p,p.locator('details form'),'Save linked adjustment',category='labor',credit='10',reason='Correct approved allocation')
                        assert 'Correction to statement' in p.locator('main').inner_text()
                        p.goto(statement)
                        assert '100.00' in p.locator('main').inner_text()
                    p.goto(base+'/documents/'+e)
                    click(p,p.locator('form').filter(has=p.locator('select[name=type]')),'Finalize customer copy',type='Handover')
                    hand=savefile(p,p.get_by_role('link',name='PDF',exact=True),out/f'{number}-handover.pdf')
                    pages=PdfReader(hand).pages
                    content=' '.join(pg.extract_text() for pg in pages)
                    assert client in content and 'PRIVATE-INDEX' not in content
                    if number==2:assert len(pages)>1 and 'Ridge live test pending' in content and 'Sam Field' in content
                    handover_zip=savefile(p,p.get_by_role('link',name=re.compile('handover package')),out/f'{number}-customer.zip')
                    with zipfile.ZipFile(handover_zip) as z:
                        docs=' '.join(z.read(n).decode() for n in z.namelist() if n.endswith(('.html','.json','.csv')))
                        assert 'PRIVATE-INDEX' not in docs and all(c not in docs for c in clients if c!=client)
                    print(f'PASS {model}: {client}, proposal, delivery, handover ({len(pages)} pages), billing PDF and CSV',flush=True)
                p.goto(base+'/directory')
                p.set_viewport_size({'width':360,'height':800})
                no_overflow(p)
                p.keyboard.press('Tab')
                assert p.evaluate("document.activeElement!==document.body")
                if package:
                    import subprocess
                    restored=root/'Second release'
                    with zipfile.ZipFile(package) as z:z.extractall(restored)
                    bundle=root/'private-test.folio'
                    subprocess.run([installation/'runtime/python.exe',installation/'folio.py','--db',installation/'data/folio.sqlite3','backup',bundle],check=True,capture_output=True)
                    subprocess.run([restored/'runtime/python.exe',restored/'folio.py','--db',restored/'data/folio.sqlite3','restore',bundle],check=True,capture_output=True)
                    recovered,other=start(restored)
                    try:
                        copy=browser.new_page()
                        login(copy,other,'owner',PASSWORD)
                        copy.goto(other+'/practice')
                        assert all(c in copy.locator('main').inner_text() for c in clients)
                        copy.goto(other+'/practice/time/3')
                        assert 'Traced support intake' in copy.locator('main').inner_text()
                        copy.goto(other+'/e/2/Work%20log')
                        assert 'Approve revised access window' in copy.locator('main').inner_text()
                        copy.goto(other+'/practice/quote/4')
                        assert 'Accepted' in copy.locator('main').inner_text()
                        copy.goto(other+'/e/3/report?audience=Internal')
                        assert 'PRIVATE-INDEX-42' in copy.locator('main').inner_text()
                        for doc in ('/practice/time/3/statement/3?format=pdf','/documents/3/3/pdf'):
                            assert copy.request.get(other+doc).body()==p.request.get(base+doc).body()
                        print('PASS full commercial backup on second bundled installation; notes, decision, accepted quote, time, statement and identical PDFs',flush=True)
                    finally:stop(restored,recovered)
                assert not external,external
                browser.close()
        finally:
            if package:stop(installation,proc)
            else:proc.terminate();proc.wait(10)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--package',type=Path)
    args=parser.parse_args()
    journey(args.out,args.package)








