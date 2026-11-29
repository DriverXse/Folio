import csv
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from folio import create_app
from folio.demo import seed
from folio.domain import GROUPS, REPORTS, STARTERS
from folio.store import ROOT, connect, initialize

class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=tempfile.TemporaryDirectory()
        cls.original=Path(cls.base.name)/'seed.db'
        initialize(cls.original)
        with connect(cls.original) as db:seed(db,'fictional-test-password')

    @classmethod
    def tearDownClass(cls):cls.base.cleanup()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'test.db'
        shutil.copyfile(self.original,self.path)
        self.app=create_app(self.path)
        self.app.testing=True
        self.client=self.login('consultant')

    def login(self,name):
        c=self.app.test_client()
        c.get('/login')
        with c.session_transaction() as s:csrf=s['csrf']
        res=c.post('/login',data={'username':name,'password':'fictional-test-password','_csrf':csrf})
        self.assertEqual(res.status_code,302)
        return c

    def write(self,e,action,body,c=None,code=200):
        c=c or self.client
        with c.session_transaction() as s:csrf=s['csrf']
        res=c.post(f'/api/e/{e}/{action}',json=dict({'_request':uuid.uuid4().hex},**body),headers={'X-CSRF-Token':csrf})
        self.assertEqual(res.status_code,code,res.get_data(as_text=True))
        return res.get_json()

    def state(self,e,c=None):
        return (c or self.client).get(f'/api/e/{e}').get_json()

    def test_one_day_blank_to_template_and_report(self):
        d={'name':'One-day intake exercise','scope':'Trace Bramwell incoming cases','outcome':'Agree on escalation','start':'2026-11-28','end':'2026-11-28'}
        e=self.write(1,'engagement',d)['id']
        self.assertFalse(self.state(e)['steps'])
        previous=None
        for kind,title in [('Map intake','Bramwell channels'),('Define routing','Alex Reed escalation'),('Test routine','Sample ticket BW-333'),('Hand over','Bramwell handoff')]:
            previous=self.write(e,'step',dict(title=title,kind=kind,status='Done',owner='Alex Reed',due='2026-11-28',detail='https://private.example.invalid',depends=previous or ''))['id']
        self.write(e,'record',dict(kind='Work log',summary='Escalation route agreed',routine='Triage',location='Desk',occurred='2026-11-28T12:00',zone='America/New_York',active='40',waiting='15',next='Review tomorrow’s queue',private_note='classified-note'))
        self.write(e,'record',dict(kind='Verification',routine='Sample triage',location='Desk',operator='Support lead',method='Live test',result='Passed',expected='Route to on-call',observed='Both samples routed',source='BW-333',assistance='Independent'))
        doc=self.client.get(f'/api/e/{e}/report?type=Final&format=json').get_json()
        self.assertIn('Both samples routed',str(doc))
        self.assertNotIn('Review',doc['sections'])
        for hidden in ['classified-note','private.example.invalid','Northline']:self.assertNotIn(hidden,str(doc))
        t=self.write(e,'save-template',{})['id']
        copy=self.write(2,'engagement',dict(d,name='New neutral workflow',source=t))['id']
        rows=self.state(copy)['steps']
        self.assertEqual([s['title'] for s in rows],['Map intake','Define routing','Test routine','Hand over'])
        self.assertEqual(rows[2]['depends'],rows[1]['id'])
        self.assertTrue(all(s['status']=='Planned' and not s['owner'] and not s['detail'] and not s['due'] for s in rows))
        with connect(self.path) as db:stored=db.execute('SELECT structure FROM blueprints WHERE id=?',(t,)).fetchone()[0]
        self.assertTrue(all(set(s)=={'kind','after'} for s in json.loads(stored)))
        self.assertFalse(any(k in stored for k in ['Bramwell','Alex','http','BW-333']))

    def test_reset_seed_acceptance_and_vendor_closure(self):
        doc=self.client.get('/api/e/2/report?type=Handover&format=json').get_json()['sections']
        checks=doc['Verification']
        self.assertEqual([r['Result'] for r in checks],['Failed','Passed','Discussed'])
        self.assertEqual(checks[2]['Method'],'Walkthrough')
        self.assertEqual(checks[1]['Retest of'],checks[0]['Record'].split('#')[1])
        self.assertEqual(doc['Client acceptance'][0]['Accepted scope or decision'],'Harbor restart only')
        self.assertEqual(doc['Vendor updates'][0]['Vendor ticket state'],'Closed')
        condition=doc['Conditions and next actions'][0]
        self.assertEqual((condition['Status'],condition['Action owner']),('Open','Jo Finch'))
        self.assertIn('Reserve',condition['Next action'])
        self.assertIn('2026-11-05',str(doc['Change history']))
        self.assertIn('2026-11-08',str(doc['Change history']))
        self.assertTrue(any(r['Status']=='Underway' for r in doc['Work plan']))

    def test_schedule_filters_reorder_and_optimistic_lock(self):
        rows=self.state(1)['steps']
        parent=rows[1]
        original=parent['due']
        form=dict(parent,depends='',position='3',due='2026-12-02',reason='Client window moved',decision='Decision 42')
        self.assertIn(rows[3]['title'],self.client.get(f"/e/1/step/{parent['id']}").get_data(as_text=True))
        self.write(1,'step',form)
        self.write(1,'step',form,code=409)
        now=self.state(1)
        after=next(x for x in now['steps'] if x['id']==parent['id'])
        self.assertEqual((after['original'],after['due'],after['position']),(original,'2026-12-02',3))
        hist=now['entries'][0]['data']
        self.assertEqual(hist['reason'],'Client window moved')
        self.assertIn(rows[3]['title'],hist['affected'])
        self.write(1,'step',dict(after,depends=rows[3]['id'],reason='Cycle'),code=400)
        self.write(1,'step',dict(after,depends='',status='Skipped',reason='Out of scope'))
        self.assertFalse(any(r['kind']=='Acceptance' for r in self.state(1)['entries']))
        self.assertIn('No steps match',self.client.get('/e/1/Overview?location=Elsewhere').get_data(as_text=True))
        for kind in ('Vendor promised response','Vendor deadline','Client decision deadline'):
            self.write(2,'record',dict(kind='Schedule',summary=kind,type=kind,at='2026-12-01T14:00',zone='Europe/Stockholm',source='NC-778',location='Ridge',owner='Robin Park'))
        self.assertEqual(len([r for r in self.state(2)['entries'] if r['kind']=='Schedule']),3)

    def test_review_reprioritization_preserves_conditions(self):
        c=self.login('northline')
        original=next(r for r in self.state(2,c)['entries'] if r['kind']=='Condition')
        base=dict(kind='Review plan',first='Service restart',second='Inbox cover',reason='Client priorities',owner='Jo Finch',due='2027-03-01')
        plan=self.write(2,'record',base,c)['id']
        for access in ('Stale link','Intentional restriction','Missing access','Found and used'):
            self.write(2,'record',dict(kind='Follow-up',plan=plan,routine='Service restart',baseline='Operator used handover guide',current='Deputy checked link',deputy='Jo Finch',entry='Calendar NC-12',access=access,next='Retest with deputy',owner='Robin Park',due='2027-03-03',criteria='Complete from ordinary ticket'),c)
        self.write(2,'record',dict(base,second='Device maintenance',reason='New client priority'),c)
        self.write(2,'record',dict(kind='Scope change',summary='Add device maintenance',reason='Changed quarterly priority'),c)
        doc=c.get('/api/e/2/report?type=Follow-up&format=json').get_json()
        self.assertEqual(next(r for r in self.state(2,c)['entries'] if r['id']==original['id']),original)
        self.assertEqual(doc['sections']['Conditions and next actions'][0]['Status'],'Open')
        self.assertTrue(all(k in str(doc) for k in ('Stale link','Intentional restriction','Missing access','Device maintenance','2026-12-04','Jo Finch')))
        self.write(2,'record',dict(base,second=base['first']),c,400)
        closed=dict(kind='Condition closure',condition=original['id'],summary='Deputy completed all closure checks')
        self.write(2,'record',closed,c)
        self.write(2,'record',closed,c,409)

    def test_authority_site_and_record_boundaries(self):
        operator=self.login('operator')
        check=next(r for r in self.state(2)['entries'] if r['kind']=='Verification')
        data=dict(kind='Acceptance',verification=check['id'],summary='Ridge walkthrough only',state='Deferred')
        for c in (operator,self.client):self.write(2,'record',data,c,403)
        self.write(2,'record',data,self.login('approver'))
        self.write(2,'record',dict(kind='Decision',summary='Receipt only',state='Acknowledged'),operator)
        self.write(2,'record',dict(kind='Decision',summary='Receipt only',state='Approved'),operator,403)
        self.write(2,'record',dict(check['data'],kind='Verification',method='Walkthrough',result='Passed'),code=400)
        self.write(2,'record',dict(check['data'],kind='Verification',location='Wrong site',retest=check['id']),code=400)
        self.write(1,'record',data,self.login('bramwell'),400)
        self.write(1,'step',dict(title='Invalid dependency',kind='Plan work',status='Next',depends=self.state(2)['steps'][0]['id']),code=400)

    def test_assignment_search_direct_urls_and_writes(self):
        for user,forbidden in [('operator',1),('operator',3),('unassigned',1),('consultant',3)]:
            c=self.login(user)
            for suffix in [f'/e/{forbidden}/Overview',f'/e/{forbidden}/step/2',f'/api/e/{forbidden}',f'/e/{forbidden}/record/1',f'/e/{forbidden}/report',f'/api/e/{forbidden}/report?format=json',f'/api/e/{forbidden}/report?format=csv&audience=Internal']:
                self.assertEqual(c.get(suffix).status_code,404,suffix)
            self.write(forbidden,'record',dict(kind='Decision',summary='No',state='Requested'),c,404)
            self.assertNotIn(forbidden,[h['engagement'] for h in c.get('/api/search?q=').get_json()])
        public=self.app.test_client()
        self.assertEqual(public.get('/api/e/1').status_code,401)
        self.assertEqual(public.get('/e/2/Overview').status_code,302)
        self.assertEqual(self.client.post('/api/e/1/record',json={}).status_code,403)
        self.assertEqual(self.client.get('/e/1/record/99999').status_code,404)

    def test_export_projection_and_sections(self):
        for e,own,other in [(1,'Bramwell','Northline'),(2,'Northline','Bramwell')]:
            for fmt in ('json','csv','html'):
                body=self.client.get(f'/api/e/{e}/report?format={fmt}').get_data(as_text=True)
                for excluded in ('SEALED','example.invalid',other,'Restricted note','Approved evidence link'):self.assertNotIn(excluded,body)
                self.assertIn(own,body)
                if fmt=='csv':
                    rows=list(csv.DictReader(io.StringIO(body)))
                    self.assertTrue(all(own in r['Client'] for r in rows))
            internal=self.client.get(f'/api/e/{e}/report?format=json&audience=Internal').get_data(as_text=True)
            self.assertIn('SEALED',internal)
            self.assertIn('example.invalid',internal)
        self.write(1,'sections',dict(sections='Scope|Client acceptance'))
        doc=self.client.get('/api/e/1/report?format=json').get_json()
        self.assertEqual(list(doc['sections']),['Scope'])

    def test_revoke_consultant_session_and_client_continuity(self):
        owner=self.login('northline')
        self.write(2,'revoke',dict(username='consultant'),owner)
        self.assertEqual(self.client.get('/api/e/2').status_code,404)
        self.assertEqual(self.client.get('/api/e/2/report?format=csv').status_code,404)
        self.write(2,'record',dict(kind='Decision',summary='Forbidden',state='Requested'),code=404)
        self.assertIsNotNone(self.state(1))
        self.write(2,'record',dict(kind='Decision',summary='Client continues',state='Approved'),owner)
        self.assertIn('Client continues',owner.get('/api/e/2/report?format=csv').get_data(as_text=True))

    def test_retry_starters_and_reset_starting_point(self):
        d=dict(kind='Decision',summary='One acknowledged request',state='Acknowledged',_request=uuid.uuid4().hex)
        self.assertEqual(self.write(1,'record',d)['id'],self.write(1,'record',d)['id'])
        self.write(1,'record',dict(d,summary='Changed after response loss'),code=409)
        self.assertEqual(sum(r['data'].get('summary')==d['summary'] for r in self.state(1)['entries']),1)
        for starter in STARTERS:
            self.assertEqual(self.client.get('/e/1/Templates',query_string={'starter':starter}).status_code,200)
        self.write(1,'starter',dict(name='Zero-Day',body='Private local checklist'))
        self.assertIn('Private local checklist',self.client.get('/e/1/Templates?starter=Zero-Day').get_data(as_text=True))
        self.assertNotIn('Private local checklist',self.client.get('/e/2/Templates?starter=Zero-Day').get_data(as_text=True))
        eid=self.write(1,'engagement',dict(name='Reset test',scope='Operations',outcome='Client handover',source='30-Day IT Reset'))['id']
        self.assertEqual(len(self.state(eid)['steps']),31)

    def test_backup_restore_and_upgrade_idempotence(self):
        backup=Path(self.temp.name)/'backup.db'
        restored=Path(self.temp.name)/'restored.db'
        def cli(db,*args):return subprocess.run([sys.executable,str(ROOT/'folio.py'),'--db',str(db),*map(str,args)],capture_output=True,text=True)
        self.assertEqual(cli(self.path,'backup',backup).returncode,0)
        self.assertEqual(cli(restored,'restore',backup).returncode,0)
        self.assertNotEqual(cli(restored,'restore',backup).returncode,0)
        self.assertEqual(cli(restored,'init').returncode,0)
        with connect(restored) as db,connect(self.path) as other:
            self.assertEqual(list(db.iterdump()),list(other.iterdump()))

if __name__=='__main__':unittest.main()
