"""Local-owner administrative workflows and immutable customer documents."""
import csv
import io
import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from werkzeug.utils import secure_filename
from flask import abort, g, redirect, render_template, request, Response, url_for

from . import ledger
from .store import entry, create_engagement, reset_steps, apply_structure

CURRENCIES=('SEK','USD','EUR','GBP','NOK','DKK')
MODELS=('Hourly','Fixed price','Capped estimate')

def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def profile(db):
    row=db.execute('SELECT name,title,company,email,phone,company_ref,logo FROM consultant_profile WHERE id=1').fetchone()
    return dict(row) if row else {}

def is_admin(db,user):
    return bool(user and db.execute('SELECT 1 FROM workspace_admins WHERE user=?',(user['id'],)).fetchone())

def statement_csv(doc,b):
    out=io.StringIO(newline='')
    w=csv.writer(out)
    def write(*xs):
        w.writerow([("'"+x if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) else x) for x in xs])
    write('Client','Engagement','Statement','Date','Type','Description','Minutes','Expense','Currency','Consultant','Company','Customer reference')
    tail=(doc['currency'],doc['sender']['name'],doc['sender']['company'],doc['customer'].get('reference') or '')
    prefix=(doc['customer']['name'],doc['name'],b)
    for i in doc['records']:
        write(*prefix,i['day'],i['kind'],i['label'],i['minutes'],f"{Decimal(i['cents'])/100:.2f}",*tail)
    if doc.get('adjusts'):write(*prefix,'','Correction',f"Statement #{doc['adjusts']}: {doc['reason']}",'','',*tail)
    if doc.get('milestone_label'):write(*prefix,'','Milestone',doc['milestone_label'],'','',*tail)
    for r in doc['records']:
        if r.get('unit') is not None and r['kind']=='Work':write(*prefix,r['day'],'Hourly rate',r['label'],'',f"{Decimal(r['unit'])/100:.2f}",*tail)
    for label,key in [('Labor','labor'),('Expenses','expenses'),('Total','total')]:
        write(*prefix,'','Amount',label,'',f"{Decimal(doc[key])/100:.2f}",*tail)
    return out.getvalue().encode('utf-8')

def register(app, need, values, context):
    def admin():
        need(is_admin(g.db,g.user),'Workspace administrator only.',403)

    def field(d,key,size=250,required=False):
        v=d.get(key,'')
        need(len(v)<=size and (not required or v),f'Check {key.replace("_"," ")}.')
        return v

    def day(d,key):
        try:return date.fromisoformat(field(d,key,10,True)).isoformat()
        except ValueError:abort(400,description=f'Enter a valid {key.replace("_"," ")} date.')

    def money(v):
        result=Decimal(v)
        if not result.is_finite() or result<0 or result>Decimal('100000000') or result.as_tuple().exponent < -2:
            raise ValueError()
        return int(result*100)

    def client_record(c):
        r=g.db.execute('SELECT c.*,d.contact,d.email,d.billing,d.reference FROM clients c LEFT JOIN client_details d ON d.client=c.id WHERE c.id=?',(c,)).fetchone()
        need(r,'Client unavailable.',404)
        return dict(r)

    def new_engagement(c,d):
        start=day(d,'start') if d.get('start') else ''
        end=day(d,'end') if d.get('end') else ''
        need(not start or not end or start<=end,'End date must follow the start.')
        client=client_record(c)
        e=create_engagement(g.db,c,dict(name=field(d,'name',160,True),scope=field(d,'scope',8000),outcome=field(d,'outcome',2000),
                                        start=start,end=end,lead=client.get('contact') or '',locations=field(d,'locations',1000)))
        contacts=[dict(r) for r in g.db.execute('SELECT name,duty,contact FROM people WHERE client=?',(c,))]
        if client.get('contact'):contacts.append(dict(name=client['contact'],duty='Primary contact',contact=client.get('email') or ''))
        for contact in contacts:
            entry(g.db,e,'Contact',g.user['id'],dict(name=contact['name'],duty=contact['duty'],role=contact['duty'],work_contact=contact['contact'],location=d.get('locations') or 'Client office'))
        if d.get('workflow')=='reset':
            reset_steps(g.db,e)
        elif d.get('workflow') and d['workflow']!='blank':
            tpl=g.db.execute('SELECT structure FROM blueprints WHERE id=? AND user=?',(d['workflow'],g.user['id'])).fetchone()
            need(tpl,'Workflow unavailable.',404)
            apply_structure(g.db,e,json.loads(tpl[0]))
        g.db.execute('INSERT INTO grants VALUES (?,?,?)',(g.user['id'],e,'Temporary consultant'))
        return e

    def quote(q):
        row=g.db.execute('SELECT * FROM quotes WHERE id=?',(q,)).fetchone()
        need(row,'Proposal unavailable.',404)
        if row['engagement']:context(row['engagement'])
        result=dict(row)
        result['state']=row['disposition'] or row['state']
        return result

    @app.template_filter('amount')
    def amount(cents):
        return f'{Decimal(cents)/100:,.2f}'

    @app.get('/practice')
    def practice():
        admin()
        clients=g.db.execute('SELECT * FROM clients ORDER BY name').fetchall()
        engagements=g.db.execute('SELECT e.id,e.name,c.name AS client FROM engagements e JOIN clients c ON c.id=e.client JOIN grants a ON a.engagement=e.id AND a.user=? ORDER BY c.name,e.id DESC',(g.user['id'],)).fetchall()
        quotes=g.db.execute("SELECT q.id,CASE WHEN q.state IN ('Draft','Issued') AND q.disposition='' AND json_extract(q.payload,'$.valid_until')<date('now','localtime') THEN 'Expired' ELSE coalesce(nullif(q.disposition,''),q.state) END AS state,q.engagement,c.name FROM quotes q JOIN clients c ON c.id=q.client WHERE q.engagement IS NULL OR EXISTS(SELECT 1 FROM grants a WHERE a.engagement=q.engagement AND a.user=?) ORDER BY q.id DESC",(g.user['id'],)).fetchall()
        selected=client_record(request.args['client']) if request.args.get('client') else {}
        from .practice_tools import practice_data
        return render_template('practice.html',**practice_data(g.db,selected.get('id')),profile=profile(g.db),clients=clients,engagements=engagements,quotes=quotes,selected=selected,
                               currencies=CURRENCIES,models=MODELS,today=date.today().isoformat(),eng=None)

    @app.post('/practice')
    def practice_write():
        admin()
        d=values()
        action=d.get('action')
        dest=url_for('practice')
        try:
            if action=='profile':
                keys=('name','title','company','email','phone','company_ref')
                p=[field(d,k,250,k in ('name','company')) for k in keys]
                logo=d.get('logo','')
                if logo:
                    import base64
                    need(logo.startswith('data:image/png;base64,'),'Choose a PNG logo.')
                    raw=base64.b64decode(logo[22:],validate=True)
                    need(raw.startswith(bytes.fromhex('89504e470d0a1a0a')) and len(raw)<=70000,'Choose a small PNG logo.')
                    from PIL import Image
                    try:
                        with Image.open(io.BytesIO(raw)) as image:
                            need(image.format=='PNG' and image.width<=2048 and image.height<=2048,'Choose a PNG up to 2048 pixels per side.')
                            image.verify()
                    except (OSError,Image.DecompressionBombError):abort(400,description='Choose a readable PNG logo.')
                g.db.execute('INSERT OR REPLACE INTO consultant_profile VALUES (1,?,?,?,?,?,?,?)',(*p,logo))
            elif action in ('client','edit_client'):
                c=int(d.get('client',0)) if action=='edit_client' else None
                name=field(d,'name',160,True)
                need(not g.db.execute('SELECT 1 FROM clients WHERE name=? COLLATE NOCASE AND id!=?',(name,c or 0)).fetchone(),'That client name already exists.')
                if c:
                    client_record(c)
                    g.db.execute('UPDATE clients SET name=? WHERE id=?',(name,c))
                else:
                    c=g.db.execute('INSERT INTO clients(name) VALUES (?)',(name,)).lastrowid
                g.db.execute('INSERT OR REPLACE INTO client_details VALUES (?,?,?,?,?)',(c,*(field(d,k,1000) for k in ('contact','email','billing','reference'))))
                dest=url_for('practice',client=c)
            elif action=='engagement':
                c=int(d['client'])
                client_record(c)
                dest=f'/e/{new_engagement(c,d)}/Overview'
            elif action=='preset':
                label=field(d,'preset_name',120,True)
                keys=('name','scope','outcome','excluded','conditions','criteria','model','currency','cap','cap_expenses','default_billable')
                keys+=tuple(f'{prefix}{i}' for prefix in ('line','qty','rate') for i in range(1,7))
                body=json.dumps({k:d.get(k,'') for k in keys})
                g.db.execute('INSERT INTO presets(name,body) VALUES (?,?) ON CONFLICT(name) DO UPDATE SET body=excluded.body',(label,body))
                dest=url_for('practice',client=int(d['client']))
            elif action=='quote':
                c=int(d['client'])
                customer=client_record(c)
                sender=profile(g.db)
                need(sender,'Save your consultant profile first.')
                model=field(d,'model',30,True)
                currency=field(d,'currency',3,True)
                need(model in MODELS and currency in CURRENCIES,'Choose a valid pricing model and currency.')
                lines=[]
                for i in range(1,7):
                    label=field(d,f'line{i}',200)
                    qty=field(d,f'qty{i}',12)
                    rate=field(d,f'rate{i}',16)
                    if not (label or qty or rate): continue
                    need(label and qty and rate,'Each line needs a description, quantity and rate.')
                    q=Decimal(qty)
                    need(q.is_finite() and 0<q<=100000 and q.as_tuple().exponent>=-2,'Enter a positive quantity with at most two decimals.')
                    unit=money(rate)
                    total=int((q*unit).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                    lines.append(dict(label=label,qty=str(q),unit=unit,total=total))
                need(lines,'Enter a priced line.')
                cap=money(d['cap']) if d.get('cap') else None
                need((model=='Capped estimate')==(cap is not None),'Enter a cap only for capped estimates.')
                need(cap is None or cap>=sum(x['total'] for x in lines),'The cap is below the estimate.')
                replacement=int(d['replaces']) if d.get('replaces') else None
                if replacement:
                    prev=quote(replacement)
                    need(prev['client']==c and prev['state'] in ('Draft','Issued','Declined'),'Only an unaccepted proposal for this client can be revised.')
                    need(not g.db.execute('SELECT 1 FROM quotes WHERE replaces=?',(replacement,)).fetchone(),'A revision already exists. Open the latest version.',409)
                    g.db.execute("UPDATE quotes SET state='Superseded' WHERE id=?",(replacement,))
                effective=day(d,'valid_until')
                need(effective>=date.today().isoformat(),'The proposal validity date is in the past.')
                payload=dict(sender=sender,customer=customer,name=field(d,'name',160,True),scope=field(d,'scope',8000,True),
                     outcome=field(d,'outcome',2000,True),excluded=field(d,'excluded',2000),conditions=field(d,'conditions',4000),
                     model=model,currency=currency,lines=lines,cap=cap,valid_until=effective,
                     criteria=field(d,'criteria',3000),cap_expenses=d.get('cap_expenses')=='1',default_billable=d.get('default_billable','1')=='1',
                     total=sum(x['total'] for x in lines))
                q=g.db.execute('INSERT INTO quotes(client,replaces,payload,created) VALUES (?,?,?,?)',(c,replacement,json.dumps(payload),stamp())).lastrowid
                from .documents import freeze_commercial
                freeze_commercial(g.db,'Proposal',q,payload,stamp())
                dest=url_for('proposal',q=q)
            else:
                abort(400,description='Unknown workspace action.')
        except (ValueError,KeyError,InvalidOperation):
            abort(400,description='Check the dates, amounts and required fields.')
        return redirect(dest,code=303)

    @app.route('/practice/quote/<int:q>',methods=['GET','POST'])
    def proposal(q):
        admin()
        row=quote(q)
        payload=json.loads(row['payload'])
        if request.method=='GET':
            if payload['valid_until']<date.today().isoformat() and row['state'] in ('Draft','Issued'):row=dict(row,state='Expired')
            if request.args.get('format') in ('pdf','preview-pdf'):return commercial_download('Proposal',row,payload)
            return render_template('commercial.html',doc=payload,row=row,kind='proposal',blueprints=g.db.execute('SELECT id FROM blueprints WHERE user=?',(g.user['id'],)).fetchall())
        d=values()
        action=d.get('action')
        if action=='issue':
            need(row['state']=='Draft','Only a draft can be marked issued.')
            g.db.execute("UPDATE quotes SET state='Issued' WHERE id=?",(q,))
        elif action=='decline':
            need(row['state'] in ('Draft','Issued'),'This proposal is already closed.')
            g.db.execute("UPDATE quotes SET disposition='Declined' WHERE id=?",(q,))
        elif action=='accept':
            need(row['state'] in ('Draft','Issued') and not row['engagement'],'This proposal is not open for acceptance.')
            need(payload['valid_until']>=date.today().isoformat(),'The proposal expired. Make a revision first.')
            reference=field(d,'acceptance',500,True)
            need(day(d,'accepted_date')<=date.today().isoformat(),'Acceptance date cannot be in the future.')
            g.db.execute("UPDATE quotes SET state='Accepted',accepted=? WHERE id=?",((day(d,'accepted_date')+' | '+field(d,'method',80,True))+' | '+reference,q))
        elif action=='convert':
            need(row['state']=='Accepted','Record acceptance before creating an engagement.')
            e=row['engagement'] or new_engagement(row['client'],dict(payload,workflow=d.get('workflow'),start=d.get('start'),end=d.get('end'),locations=d.get('locations','')))
            if not row['engagement']:
                g.db.execute('UPDATE quotes SET engagement=? WHERE id=?',(e,q))
            return redirect(f'/e/{e}/Overview',code=303)
        else:
            abort(400,description='Unknown proposal action.')
        return redirect(url_for('proposal',q=q),code=303)


    def owned(e):
        admin()
        return context(e)

    def agreement(e):
        record=g.db.execute('SELECT payload FROM quotes WHERE engagement=? AND state=?',(e,'Accepted')).fetchone()
        return json.loads(record[0]) if record else {}

    def billing_selection(e,d):
        first,last=day(d,'first'),day(d,'last')
        need(first<=last,'Start date must precede end date.')
        a=agreement(e)
        model=a.get('model',d.get('model','Hourly'))
        currency=a.get('currency',d.get('currency','SEK'))
        need(model in MODELS and currency in CURRENCIES,'Choose a valid pricing model and currency.')
        raw=g.db.execute("""SELECT * FROM time_records WHERE engagement=? AND billable=1 AND billing_run IS NULL
                     AND day BETWEEN ? AND ? ORDER BY day,id""",(e,first,last)).fetchall()
        records=[]
        for r in raw:
            need(r['kind']!='Expense' or r['approval'],'Add the approval reference for each expense before finalizing.')
            records.append({k:r[k] for k in ('id','day','kind','label','minutes','cents','unit','approval')})
        need(records or model=='Fixed price','No unbilled entries in this period.')
        labor_minutes=sum(r['minutes'] for r in records)
        expenses=sum(r['cents'] for r in records)
        prior=[json.loads(row[0]) for row in g.db.execute('SELECT payload FROM billing_runs WHERE engagement=?',(e,))]
        need(all(x['currency']==currency for x in prior),'Use the currency of previous statements.')
        previous_labor=sum(x['labor'] for x in prior)
        rate=0
        milestone=''
        if model=='Fixed price':
            if a:
                index=d.get('milestone','')
                if index!='expenses':
                    need(index.isdigit() and int(index)<len(a['lines']),'Select an agreed milestone.')
                    line=a['lines'][int(index)]
                    milestone=index
                    labor=line['total']
                    need(not g.db.execute('SELECT 1 FROM billing_runs WHERE engagement=? AND milestone=?',(e,index)).fetchone(),'This milestone was already included.',409)
                    label=line['label']
                else:
                    labor=0
                    label='Expenses only'
            else:
                milestone=field(d,'milestone_ref',100,True)
                label=milestone
                labor=money(d.get('fixed','0'))
                need(not g.db.execute('SELECT 1 FROM billing_runs WHERE engagement=? AND milestone=?',(e,milestone)).fetchone(),'This milestone was already included.',409)
            need(labor or expenses,'No amounts to include.')
            if a:need(previous_labor+labor<=a['total']+ledger.approved_delta(g.db,e),'Amount exceeds the accepted fixed fee.')
        else:
            label=''
            for r in records:
                if r['kind']=='Work':
                    if r['unit'] is None:
                        r['unit']=a['lines'][0]['unit'] if a else money(d.get('rate',''))
                    r['amount']=ledger.extended(r['minutes'],r['unit'])
            labor=sum(r.get('amount',0) for r in records)
            rates={r['unit'] for r in records if r['kind']=='Work'}
            rate=next(iter(rates)) if len(rates)==1 else 0
            if model=='Capped estimate':
                cap=a.get('cap') if a else money(d.get('cap',''))
                used=previous_labor+labor
                if a.get('cap_expenses'):used+=sum(x['expenses'] for x in prior)+expenses
                need(used<=cap+ledger.approved_delta(g.db,e),'This selection exceeds the agreed cap. Reconcile the entries or record an agreed change.')
            need(labor or expenses,'No billable amount in the selected period.')
        return dict(first=first,last=last,model=model,currency=currency,records=records,minutes=labor_minutes,labor=labor,expenses=expenses,
                    milestone=milestone,milestone_label=label,rate=rate,total=labor+expenses,prior_statement_count=len(prior))

    @app.route('/practice/time/<int:e>',methods=['GET','POST'])
    def time(e):
        eng=owned(e)
        dest=url_for('time',e=e)
        a=agreement(e)
        if request.method=='POST':
            d=values()
            try:
                action=d.get('action','')
                if action in ('record','update'):
                    kind=field(d,'kind',10,True)
                    need(kind in ('Work','Expense'),'Choose work or expense.')
                    minutes=int(field(d,'minutes',4,True)) if kind=='Work' else 0
                    cents=money(field(d,'cost',16,True)) if kind=='Expense' else 0
                    need((kind=='Work' and 1<=minutes<=1440) or (kind=='Expense' and cents>0),'Enter a valid duration or expense amount.')
                    work_day=day(d,'date')
                    label=field(d,'label',500,True)
                    approval=field(d,'approval',200)
                    billable=d.get('billable')=='1'
                    need(kind!='Expense' or not billable or approval,'Enter the approved expense reference.')
                    if action=='update':
                        old=g.db.execute('SELECT * FROM time_records WHERE engagement=? AND user=? AND id=? AND billing_run IS NULL',(e,g.user['id'],int(d['id']))).fetchone()
                        need(old,'This entry is unavailable or already billed.',409)
                        need(old['kind']==kind,'Keep the original entry type.')
                    if kind=='Work':
                        waiting=int(d.get('waiting') or 0)
                        charge=int(d.get('charge') or minutes) if billable else 0
                        need(0<=waiting<=1440 and 0<=charge<=minutes,'Billable minutes must fit within active time.')
                        item=int(d.get('service') or 0)
                        need(0<=item<max(1,len(a.get('lines',[]))),'Choose an agreed service.')
                        data=dict(summary=label,occurred=work_day+'T12:00',zone='Local date',active=str(minutes),waiting=str(waiting),routine=d.get('routine') or 'Consulting',location=d.get('location') or 'Remote')
                        if not billable:data['internal_only']=True
                        if action=='record':
                            ident=entry(g.db,e,'Work log',g.user['id'],data)
                            ledger.work_charge(g.db,e,g.user['id'],ident,data,charge,item)
                        else:
                            need(old['work_entry'],'Legacy time entries can only be reconciled through a statement.')
                            prev=json.loads(g.db.execute('SELECT payload FROM entries WHERE id=?',(old['work_entry'],)).fetchone()[0])
                            prior=dict(prev)
                            need(not prior.get('internal_only') or not billable,'Record customer-approved work separately from internal activities.')
                            prev.update(summary=label,active=str(minutes),waiting=str(waiting),occurred=work_day+prev['occurred'][10:])
                            if not billable and prior.get('internal_only'):prev['internal_only']=True
                            entry(g.db,e,'Time correction',g.user['id'],dict(summary='Reconciled time entry',original=prior,internal_only=True,work_entry=old['work_entry']))
                            g.db.execute('UPDATE entries SET payload=? WHERE id=? AND engagement=?',(json.dumps(prev),old['work_entry'],e))
                            g.db.execute('UPDATE time_records SET day=?,label=?,minutes=?,billable=?,unit=? WHERE id=?',(work_day,label,charge,int(billable),ledger.rate_for(g.db,e,work_day,a,item),old['id']))
                    elif action=='record':
                        g.db.execute("INSERT INTO time_records(engagement,user,day,kind,label,minutes,cents,billable,approval) VALUES (?,?,?,'Expense',?,0,?,?,?)",(e,g.user['id'],work_day,label,cents,int(billable),approval))
                    else:
                        g.db.execute('UPDATE time_records SET day=?,label=?,cents=?,billable=?,approval=? WHERE id=?',(work_day,label,cents,int(billable),approval,old['id']))
                elif action=='rate':
                    ref=field(d,'approval',200,True)
                    effective=day(d,'effective')
                    need(not g.db.execute('SELECT 1 FROM time_records WHERE engagement=? AND kind=\'Work\' AND day>=?',(e,effective)).fetchone(),'Choose a date after previously recorded work.')
                    need(not g.db.execute('SELECT 1 FROM rate_history WHERE engagement=? AND day=?',(e,effective)).fetchone(),'A rate already exists for this date.')
                    g.db.execute('INSERT INTO rate_history(engagement,day,unit,reference) VALUES (?,?,?,?)',(e,effective,money(d.get('rate','')),ref))
                elif action=='bill':
                    doc=billing_selection(e,d)
                    sender=profile(g.db)
                    need(sender,'Save your consultant profile first.')
                    # Only consume the exact reviewed rows, price and period.
                    import hashlib
                    token=hashlib.sha256(json.dumps(doc,sort_keys=True).encode()).hexdigest()
                    doc.update(sender=sender,customer=client_record(eng['client']),name=eng['name'],code=eng['code'])
                    if not d.get('review_hash'):
                        return render_template('billing_review.html',doc=doc,e=e,choices=d,review_hash=token)
                    need(d['review_hash']==token,'The time log changed after review. Generate a fresh preview.',409)
                    run=g.db.execute('INSERT INTO billing_runs(engagement,start,end,payload,created,milestone) VALUES (?,?,?,?,?,?)',(e,doc['first'],doc['last'],json.dumps(doc),stamp(),doc['milestone'] or None)).lastrowid
                    g.db.executemany('UPDATE time_records SET billing_run=? WHERE id=?',[(run,x['id']) for x in doc['records']])
                    from .documents import freeze_commercial
                    freeze_commercial(g.db,'Statement',run,doc,stamp())
                    dest=url_for('statement',e=e,b=run)
                else: abort(400,description='Unknown time action.')
            except (ValueError,KeyError,InvalidOperation):
                abort(400,description='Check the dates, amounts and required fields.')
            return redirect(dest,code=303)
        rows=g.db.execute("SELECT t.*,json_extract(r.payload,'$.active') AS active,json_extract(r.payload,'$.waiting') AS waiting FROM time_records t LEFT JOIN entries r ON r.id=t.work_entry WHERE t.engagement=? ORDER BY day DESC,t.id DESC",(e,)).fetchall()
        runs=g.db.execute('SELECT id,start,end FROM billing_runs WHERE engagement=? ORDER BY id DESC',(e,)).fetchall()
        edit=next((r for r in rows if str(r['id'])==request.args.get('edit') and r['user']==g.user['id'] and not r['billing_run']),None)
        return render_template('time.html',eng=eng,items=[eng],rows=rows,runs=runs,edit=edit,agreement=a,today=date.today().isoformat(),
                               currencies=CURRENCIES,models=MODELS,total=sum(int(r['active'] or r['minutes']) for r in rows),pending=sum(r['minutes'] for r in rows if r['billable'] and not r['billing_run']))

    @app.post('/practice/time/<int:e>/statement/<int:b>/adjust')
    def adjust(e,b):
        owned(e)
        original=g.db.execute('SELECT * FROM billing_runs WHERE id=? AND engagement=? AND adjusts IS NULL',(b,e)).fetchone()
        need(original,'Original statement unavailable.',404)
        old=json.loads(original['payload'])
        d=values()
        try:credit=money(d.get('credit',''))
        except (ValueError,InvalidOperation):abort(400,description='Enter a positive credit.')
        category=field(d,'category',20,True)
        need(category in ('labor','expenses'),'Choose labor or expenses.')
        prior=g.db.execute('SELECT payload FROM billing_runs WHERE adjusts=?',(b,)).fetchall()
        need(credit>0,'Enter a positive correction amount.')
        if d.get('direction','Credit')=='Increase':
            terms=agreement(e)
            all_runs=[json.loads(r[0]) for r in g.db.execute('SELECT payload FROM billing_runs WHERE engagement=?',(e,))]
            if terms.get('model')=='Fixed price' and category=='labor':
                need(credit+sum(r['labor'] for r in all_runs)<=terms['total']+ledger.approved_delta(g.db,e),'Correction exceeds the agreed fixed price.')
            if terms.get('model')=='Capped estimate' and (category=='labor' or terms.get('cap_expenses')):
                used=sum(r['total'] if terms.get('cap_expenses') else r['labor'] for r in all_runs)
                need(used+credit<=terms['cap']+ledger.approved_delta(g.db,e),'Correction exceeds the agreed cap.')
            credit=-credit
        else:
            need(credit<=old[category]+sum(json.loads(r[0])[category] for r in prior),'Credit exceeds the remaining original amount.')
        reason=field(d,'reason',500,True)
        doc=dict(old,first=date.today().isoformat(),last=date.today().isoformat(),minutes=0,rate=0,records=[],
                 labor=-credit if category=='labor' else 0,expenses=-credit if category=='expenses' else 0,total=-credit,
                 milestone='',milestone_label='',adjusts=b,reason=reason)
        ident=g.db.execute('INSERT INTO billing_runs(engagement,start,end,payload,created,adjusts) VALUES (?,?,?,?,?,?)',
                           (e,doc['first'],doc['last'],json.dumps(doc),stamp(),b)).lastrowid
        from .documents import freeze_commercial
        freeze_commercial(g.db,'Statement',ident,doc,stamp())
        return redirect(url_for('statement',e=e,b=ident),303)

    def commercial_download(kind,row,doc):
        from .documents import commercial_pdf,download
        stored=g.db.execute('SELECT content FROM commercial_files WHERE kind=? AND record=?',(kind,row['id'])).fetchone()
        data=stored[0] if stored else commercial_pdf(doc,kind,row['id'],row['created'])
        if request.args.get('format')=='preview-pdf':return Response(data,mimetype='application/pdf')
        label=secure_filename(doc['customer']['name'])[:60] or 'Client'
        return download(data,'application/pdf',f"Folio-{label}-{kind}-{row['id']}.pdf")

    @app.get('/practice/time/<int:e>/statement/<int:b>')
    def statement(e,b):
        owned(e)
        row=g.db.execute('SELECT * FROM billing_runs WHERE id=? AND engagement=?',(b,e)).fetchone()
        need(row,'Statement unavailable.',404)
        doc=json.loads(row['payload'])
        if request.args.get('format') in ('pdf','preview-pdf'):return commercial_download('Statement',row,doc)
        if request.args.get('format')=='csv':
            frozen=g.db.execute("SELECT content FROM commercial_files WHERE kind='Statement CSV' AND record=?",(b,)).fetchone()
            data=frozen[0] if frozen else statement_csv(doc,b)
            return Response(data,mimetype='text/csv',headers={'Content-Disposition':f'attachment; filename="Folio-{secure_filename(doc["customer"]["name"])[:60]}-Statement-{b}.csv"'})
        return render_template('commercial.html',doc=doc,row=row,kind='statement')











