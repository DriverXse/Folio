import uuid
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from folio import create_app
from folio.store import add_user, connect

class BusinessFlow(unittest.TestCase):
    def test_from_client_to_invoice_basis_with_scope_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            dbpath=Path(tmp)/'sample.db'
            app=create_app(dbpath)
            with connect(dbpath) as db:
                owner=add_user(db,'sample','Test Owner','some-private-password')
                outsider=add_user(db,'outsider','Other User','some-other-password')
                db.execute('INSERT INTO workspace_admins VALUES (?)',(owner,))
            c=app.test_client()
            c.get('/login')
            with c.session_transaction() as sess: sess['user']=owner
            def post(url,**data):
                with c.session_transaction() as sess: csrf=sess['csrf']
                return c.post(url,data={'_csrf':csrf,'_request':uuid.uuid4().hex,**data})
            self.assertEqual(c.get('/practice').status_code,200)
            self.assertEqual(c.post('/practice',data={'action':'profile'}).status_code,403)
            self.assertEqual(post('/practice',action='profile',name='First Consultant',company='Example Consultancy',email='service@example.com').status_code,303)
            new=post('/practice',action='client',name='Example Customer',contact='Client Lead',reference='PO-001')
            self.assertEqual(new.status_code,303)
            self.assertIn(b'New proposal',c.get(new.location).data)
            cid=new.location.split('=')[-1]
            today=date.today().isoformat()
            q=post('/practice',action='quote',client=cid,model='Hourly',currency='SEK',name='One-day support review',
                   scope='Review support intake',outcome='Agree an escalation route',valid_until=today,line1='Consulting',qty1='5',rate1='1000')
            self.assertEqual(q.status_code,303)
            self.assertIn(b'Example Consultancy',c.get(q.location).data)
            self.assertEqual(post(q.location,action='issue').status_code,303)
            self.assertEqual(post(q.location,action='accept',acceptance='Email from customer',method='Email',accepted_date=today).status_code,303)
            converted=post(q.location,action='convert')
            self.assertEqual(converted.status_code,303)
            self.assertEqual(post(q.location,action='convert').location,converted.location)
            e=converted.location.split('/')[2]
            url='/practice/time/'+e
            self.assertIn(b'Time &amp; billing',c.get(url).data)
            for label,kind,minutes,cost,billable in [('Support work','Work','300','','1'),('Internal note','Work','30','','0'),('Parking','Expense','','75','1')]:
                self.assertEqual(post(url,action='record',date=today,label=label,kind=kind,minutes=minutes,cost=cost,billable=billable,approval='PO-001').status_code,303)
            opts=dict(action='bill',first=today,last=today,rate='99999')
            review=post(url,**opts)
            self.assertEqual(review.status_code,200)
            self.assertIn(b'5,075.00',review.data)
            self.assertNotIn(b'Internal note',review.data)
            key=re.search(rb'name="review_hash" value="([a-f0-9]+)"',review.data)[1].decode()
            result=post(url,review_hash=key,**opts)
            self.assertEqual(result.status_code,303)
            self.assertIn(b'Example Consultancy',c.get(result.location).data)
            self.assertIn(b'5075.00',c.get(result.location+'?format=csv').data)
            self.assertEqual(post(url,review_hash=key,**opts).status_code,400)
            with connect(dbpath) as db: billed=db.execute('SELECT id FROM time_records WHERE billing_run IS NOT NULL').fetchone()[0]
            self.assertEqual(post(url,action='update',id=billed,date=today,label='changed',kind='Work',minutes='10',billable='1').status_code,409)
            self.assertEqual(post('/practice',action='profile',name='New Consultant',company='New Company').status_code,303)
            self.assertIn(b'Example Consultancy',c.get(q.location).data)
            self.assertIn(b'Example Consultancy',c.get(result.location).data)
            self.assertIn(b'New Company',c.get(f'/e/{e}/report?format=json').data)
            with c.session_transaction() as sess: sess['user']=outsider
            self.assertEqual(c.get('/practice').status_code,403)
            self.assertEqual(c.get(result.location).status_code,403)
            self.assertEqual(c.get(f'/e/{e}/report').status_code,404)




