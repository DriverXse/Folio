import hashlib
import io
import json
import re
import sqlite3
import tempfile
import unittest
import uuid
import zipfile
from datetime import date,timedelta
from pathlib import Path

from folio import create_app
from folio.backup import backup,restore
from folio.demo import seed
from folio.store import ROOT,add_user,connect,initialize
from pypdf import PdfReader

class ReleaseGates(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.dbpath=self.root/'test.db'
        self.app=create_app(self.dbpath)
        self.c=self.app.test_client()
        self.c.get('/')
        self.today=date.today().isoformat()
        self.pw='fictional-release-test-only'
        setup=self.post('/owner/setup',username='owner',name='Owner',password=self.pw,confirm=self.pw)
        self.proof=re.search(b'<code>([^<]+)',setup.data)[1].decode()
        self.login()
        self.post('/practice',action='profile',name='Owner',company='Juniper Practice')
        self.client_id=self.post('/practice',action='client',name='Juniper Test',reference='TEST-17').location.split('=')[-1]

    def login(self):
        self.c.get('/login')
        response=self.post('/login',username='owner',password=self.pw)
        self.assertEqual(response.status_code,302)

    def post(self,url,**fields):
        with self.c.session_transaction() as session:key=session['csrf']
        return self.c.post(url,data={'_csrf':key,'_request':uuid.uuid4().hex,**fields})

    def offer(self,model='Hourly',**changes):
        fields=dict(action='quote',client=self.client_id,name='Desk review',scope='Intake',outcome='Triage verified',model=model,currency='USD',valid_until=self.today,line1='Review',qty1='1',rate1='100')
        r=self.post('/practice',**dict(fields,**changes))
        self.assertEqual(r.status_code,303,r.data)
        return r.location

    def engage(self,model='Hourly',**changes):
        q=self.offer(model,**changes)
        r=self.post(q,action='accept',accepted_date=self.today,method='Purchase order',acceptance='PO-17')
        self.assertEqual(r.status_code,303)
        dest=self.post(q,action='convert').location
        return q,int(dest.split('/')[2])

    def expect_bill(self,e,**fields):
        url=f'/practice/time/{e}'
        opts=dict(action='bill',first=self.today,last=self.today,**fields)
        preview=self.post(url,**opts)
        self.assertEqual(preview.status_code,200,preview.data)
        token=re.search(rb'name="review_hash" value="([a-f0-9]+)"',preview.data)[1].decode()
        receipt=uuid.uuid4().hex
        a=self.post(url,**opts,review_hash=token,_request=receipt)
        b=self.post(url,**opts,review_hash=token,_request=receipt)
        self.assertEqual((a.status_code,b.status_code,b.location),(303,303,a.location))
        return a.location

    def work(self,e,minutes=60,when=None,label='Checked queue',**changes):
        return self.post(f'/practice/time/{e}',**dict(dict(action='record',kind='Work',date=when or self.today,label=label,minutes=minutes,billable='1',waiting='20'),**changes))

    def test_owner_recovery_once_and_session_invalidation(self):
        self.assertEqual(self.c.get('/owner/setup').status_code,409)
        second=self.app.test_client()
        second.get('/login')
        with second.session_transaction() as s:key=s['csrf']
        fields=dict(username='owner',confirm='new-fictional-password',password='new-fictional-password',_csrf=key)
        self.assertEqual(second.post('/owner/recover',data=dict(fields,proof='wrong')).status_code,403)
        self.assertEqual(second.post('/owner/recover',data=dict(fields,proof=self.proof)).status_code,200)
        self.assertEqual(self.c.get('/practice').status_code,302)
        second.get('/login')
        with second.session_transaction() as s:fields['_csrf']=s['csrf']
        self.assertEqual(second.post('/owner/recover',data=dict(fields,proof=self.proof)).status_code,403)

    def test_retries_validation_archive_restore(self):
        key=uuid.uuid4().hex
        fields=dict(action='engagement',client=self.client_id,name='Independent job',scope='Map',outcome='Guide',_request=key)
        first=self.post('/practice',**fields)
        self.assertEqual(first.location,self.post('/practice',**fields).location)
        self.assertEqual(self.post('/practice',**dict(fields,name='Changed')).status_code,409)
        e=int(first.location.split('/')[2])
        q,other=self.engage()
        for c in [dict(engagement=e),{}]:
            url='/practice/client/'+self.client_id
            self.assertEqual(self.post(url,action='archive',state='archive',**c).status_code,303)
            self.assertIn(b'Independent job',self.c.get('/directory?q=Independent&status=archived').data)
            self.assertNotIn(b'Independent job',self.c.get('/directory?q=Independent&status=active').data)
            self.post(url,action='archive',state='restore',**c)
        self.assertIn(b'Independent job',self.c.get('/directory?q=Independent').data)
        self.assertIn(b'Juniper Practice',self.c.get(q).data)

    def test_expiration_replacement_and_terms(self):
        q=self.offer()
        yesterday=(date.today()-timedelta(days=1)).isoformat()
        with connect(self.dbpath) as db:
            db.execute("UPDATE quotes SET payload=json_set(payload,'$.valid_until',?)",(yesterday,))
        self.assertIn(b'Expired',self.c.get(q).data)
        self.assertEqual(self.post(q,action='accept',acceptance='late').status_code,400)
        rev=self.offer(replaces=q.split('/')[-1],rate1='125')
        self.assertIn(b'Superseded',self.c.get(q).data)
        self.assertEqual(self.post(rev,action='accept',accepted_date=self.today,method='Email',acceptance='REF-2').status_code,303)
        self.assertIn(b'REF-2',self.c.get(rev).data)
        self.assertIn(b'100.00',self.c.get(q).data)

    def test_caps_expenses_partial_time_and_overlap(self):
        for included in ['0','1']:
            q,e=self.engage('Capped estimate',cap='100',cap_expenses=included)
            self.assertEqual(self.work(e,charge=54).status_code,303)
            url=f'/practice/time/{e}'
            expense=dict(action='record',kind='Expense',date=self.today,label='Meter',cost='15',billable='1')
            self.assertEqual(self.post(url,**expense).status_code,400)
            self.post(url,**expense,approval='PO-17')
            if included=='1':
                self.assertIn(b'exceeds the agreed cap',self.post(url,action='bill',first=self.today,last=self.today).data)
                with connect(self.dbpath) as db:tid=db.execute("SELECT id FROM time_records WHERE engagement=? AND kind='Expense'",(e,)).fetchone()[0]
                self.post(url,**dict(expense,action='update',cost='10',id=tid,approval='PO-17'))
            statement=self.expect_bill(e)
            self.assertEqual(self.post(url,action='bill',first=self.today,last=self.today).status_code,400)
            self.assertEqual(self.post(statement+'/adjust',category='expenses',credit='1000',reason='bad').status_code,400)
            credit=self.post(statement+'/adjust',category='labor',credit='10',reason='Agreed credit')
            self.assertEqual(credit.status_code,303)
            self.assertIn(b'Agreed credit',self.c.get(credit.location+'?format=csv').data)
            self.assertNotIn(b'Agreed credit',self.c.get(statement+'?format=csv').data)

    def test_rate_history_and_interim_milestone(self):
        q,e=self.engage()
        self.work(e)
        tomorrow=(date.today()+timedelta(days=1)).isoformat()
        url=f'/practice/time/{e}'
        self.assertEqual(self.post(url,action='rate',effective=tomorrow,rate='120',approval='R-18').status_code,303)
        self.work(e,when=tomorrow)
        with connect(self.dbpath) as db:self.assertEqual([r[0] for r in db.execute('SELECT unit FROM time_records ORDER BY id')],[10000,12000])
        q,e=self.engage('Fixed price',line2='Handover',qty2='1',rate2='300')
        self.work(e,minutes=5)
        first=self.expect_bill(e,milestone='0')
        second=self.expect_bill(e,milestone='1')
        self.assertIn(b'100.00',self.c.get(first+'?format=csv').data)
        self.assertIn(b'300.00',self.c.get(second+'?format=csv').data)
        self.assertEqual(self.post(f'/practice/time/{e}',action='bill',first=self.today,last=self.today,milestone='0').status_code,409)

    def test_backup_complete_portable_docs_and_snapshot_stability(self):
        q,e=self.engage()
        self.work(e)
        statement=self.expect_bill(e)
        self.post(f'/api/e/{e}/record',kind='Decision',summary='Client consulted',state='Acknowledged',private_note='RESTRICTED-17',_request=uuid.uuid4().hex)
        self.post(f'/documents/{e}',type='Handover')
        with connect(self.dbpath) as db:ident=db.execute('SELECT id FROM snapshots').fetchone()[0]
        routes=[q+'?format=pdf',statement+'?format=pdf',f'/documents/{e}/{ident}/pdf',f'/documents/{e}/{ident}/html',f'/documents/{e}/{ident}/json',f'/documents/{e}/{ident}/csv']
        original=[self.c.get(r).data for r in routes]
        self.post('/practice',action='profile',name='New Owner',company='Changed Firm')
        self.post('/practice',action='edit_client',client=self.client_id,name='Changed customer')
        self.assertEqual(original,[self.c.get(r).data for r in routes])
        package=self.c.get(f'/documents/{e}/package').data
        with zipfile.ZipFile(io.BytesIO(package)) as z:
            self.assertIn('index.html',z.namelist())
            self.assertTrue(all('RESTRICTED-17' not in z.read(n).decode() for n in z.namelist() if not n.endswith('.pdf')))
        full=self.root/'full.folio'
        restored=self.root/'restored.db'
        backup(self.dbpath,full)
        restore(full,restored)
        with connect(self.dbpath) as a,connect(restored) as b:self.assertEqual(list(a.iterdump()),list(b.iterdump()))
        restored_app=create_app(restored)
        self.c=restored_app.test_client()
        self.login()
        self.assertEqual(original,[self.c.get(r).data for r in routes])
        broken=self.root/'broken.folio'
        with zipfile.ZipFile(full) as src,zipfile.ZipFile(broken,'w') as dst:
            dst.writestr('workspace.db',src.read('workspace.db')+b'changed')
            dst.writestr('manifest.json',src.read('manifest.json'))
        with self.assertRaises(ValueError):restore(broken,self.root/'wrong.db')
        self.assertFalse((self.root/'wrong.db').exists())
        with self.assertRaises(FileExistsError):restore(full,restored)

    def test_migration_v1_copy_and_rollback(self):
        old=self.root/'v1.db'
        with connect(old) as db:
            db.executescript((ROOT/'folio/migrations/001.sql').read_text())
            db.execute("INSERT INTO settings VALUES ('secret','fictional-in-memory-test-value')")
            seed(db,'fictional-test-access')
        before=hashlib.sha256(old.read_bytes()).digest()
        frozen=self.root/'v1.folio'
        backup(old,frozen)
        candidate=self.root/'candidate.db'
        restore(frozen,candidate)
        initialize(candidate);initialize(candidate)
        with connect(candidate) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],5)
            self.assertTrue(db.execute("SELECT 1 FROM entries WHERE kind='Verification'").fetchone())
        rollback=self.root/'rollback.db'
        restore(frozen,rollback)
        with connect(rollback) as a,connect(old) as b:self.assertEqual(list(a.iterdump()),list(b.iterdump()))
        self.assertEqual(before,hashlib.sha256(old.read_bytes()).digest())



    def test_customer_billing_bounds_private_exports_and_revocation(self):
        q,e=self.engage()
        self.work(e)
        self.work(e,billable='0',label='PRIVATE-PRACTICE')
        statement=self.expect_bill(e)
        url=f'/practice/client/{self.client_id}/billing'
        data=self.c.get(url+'?format=zip').data
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(len(z.namelist()),2)
            self.assertIn(b'100.00',z.read('reconciliation.csv'))
            pdf=PdfReader(io.BytesIO(z.read(next(n for n in z.namelist() if n.endswith('.pdf')))))
            self.assertNotIn('PRIVATE-PRACTICE',' '.join(p.extract_text() for p in pdf.pages))
        self.assertEqual(self.c.get(url+'?engagement=99999&format=zip').status_code,404)
        with connect(self.dbpath) as db:
            op=add_user(db,'staff','Operator',self.pw)
            db.execute('INSERT INTO grants VALUES (?,?,?)',(op,e,'Operator'))
        other=self.app.test_client()
        other.get('/login')
        with other.session_transaction() as sess:sess['user']=op
        self.assertEqual(other.get(statement+'?format=pdf').status_code,403)
        self.assertEqual(other.get(url+'?format=zip').status_code,403)
        self.assertEqual(other.get(q+'?format=pdf').status_code,403)
        self.assertNotIn(b'PRIVATE-PRACTICE',other.get(f'/api/e/{e}').data)
        self.assertEqual(other.get('/api/search?q=PRIVATE-PRACTICE').json,[])
        self.assertEqual(other.get(f'/api/e/{e}/report?audience=Internal').status_code,403)
        self.post(f'/documents/{e}',type='Status')
        with connect(self.dbpath) as db:db.execute("DELETE FROM grants WHERE engagement=? AND user=(SELECT id FROM users WHERE username='owner')",(e,))
        for route in [q,q+'?format=pdf',statement+'?format=csv',f'/documents/{e}/package',f'/documents/{e}/1/pdf']:
            self.assertEqual(self.c.get(route).status_code,404)
        self.assertEqual(other.get(f'/documents/{e}/package').status_code,200)

    def test_service_preset_logo_contact_and_followup_seed(self):
        import base64
        from PIL import Image
        buf=io.BytesIO()
        Image.new('RGB',(24,24),'green').save(buf,format='PNG')
        logo='data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode()
        self.assertEqual(self.post('/practice',action='profile',name='Owner',company='Juniper Practice',logo=logo).status_code,303)
        self.post('/practice/client/'+self.client_id,action='person',name='Dee Field',duty='Decision authority',contact='Dee, purchasing')
        self.post('/practice',action='preset',client=self.client_id,preset_name='Discovery',model='Hourly',line1='Service review',qty1='2',rate1='120')
        page=self.c.get('/practice?client='+self.client_id+'&preset=1')
        self.assertIn(b'value="Service review"',page.data)
        self.post('/practice',action='preset',client=self.client_id,preset_name='Discovery',line1='Revised service')
        self.assertIn(b'value="Revised service"',self.c.get('/practice?client='+self.client_id+'&preset=1').data)
        q,e=self.engage()
        self.assertIn(b'Dee Field',self.c.get(f'/e/{e}/Contacts').data)
        report=PdfReader(io.BytesIO(self.c.get(q+'?format=pdf').data))
        self.assertTrue(report.pages[0].images)
        review=self.post(f'/api/e/{e}/record',kind='Review plan',first='Restart',second='Routing',reason='Priority',owner='Sam',due=self.today,_request=uuid.uuid4().hex).json['id']
        follow=self.post(f'/api/e/{e}/record',kind='Follow-up',plan=review,routine='Restart',baseline='Prior routine',current='Link moved',deputy='Sam',entry='CAL-2',access='Stale link',next='Publish updated guide',owner='Sam',due=self.today,criteria='Deputy can use it',_request=uuid.uuid4().hex).json['id']
        page=self.c.get(f'/practice?client={self.client_id}&follow={follow}')
        self.assertIn(b'Publish updated guide',page.data)
        self.assertIn(b'Deputy can use it',page.data)
        with connect(self.dbpath) as db:self.assertEqual(db.execute('SELECT count(*) FROM quotes').fetchone()[0],1)



    def test_blocker_index_closeout_and_archive_search(self):
        q,e=self.engage()
        def record(kind,**data):
            r=self.post(f'/api/e/{e}/record',kind=kind,_request=uuid.uuid4().hex,**data)
            self.assertEqual(r.status_code,200,r.data)
            return r.json['id']
        b=record('Blocker',summary='Await access',requested=self.today,owner='Rae',due=self.today,ticket='R-5',impact='Pause test',mitigation='Use other site',continuing='Harbor work',state='Open')
        record('Blocker resolution',blocker=b,summary='Owner supplied access',resolved=self.today,owner='Rae')
        record('Document index',summary='Deputy guide',owner='Rae',entry='CAT-22',reference='https://example.invalid/guide')
        record('Access closeout',summary='Temporary permission returned',owner='Rae',due=self.today,state='Returned')
        self.post(f'/documents/{e}',type='Handover')
        doc=self.c.get(f'/documents/{e}/1/json').get_json()
        self.assertIn('Deputy guide',str(doc))
        self.assertIn('Temporary permission returned',str(doc))
        self.assertNotIn('example.invalid',str(doc))
        self.assertIn('Resolved',str(doc['sections']['Conditions and next actions']))
        self.assertIn(b'/documents/',self.c.get('/directory?q=Handover').data)
        self.assertEqual(self.c.get(q+'?format=preview-pdf').data,self.c.get(q+'?format=pdf').data)

