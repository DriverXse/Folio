"""Client intake, reusable commercial terms and the authorized directory."""
import hashlib
import json
import uuid
from datetime import date
from flask import g, redirect, request, render_template, url_for
from .business import is_admin


def practice_data(db, client):
    def rows(table):
        return db.execute(f'SELECT * FROM {table} WHERE client=? ORDER BY id DESC',(client,)).fetchall()
    initial={}
    preset=request.args.get('preset')
    if preset:
        row=db.execute('SELECT body FROM presets WHERE id=?',(preset,)).fetchone()
        if row: initial=json.loads(row[0])
    inquiry=next((r for r in rows('inquiries') if str(r['id'])==request.args.get('inquiry')),None)
    if inquiry: initial.update(name=inquiry['title'],scope=inquiry['next'])
    revision=db.execute('SELECT payload,id FROM quotes WHERE id=? AND client=? AND engagement IS NULL',(request.args.get('revise'),client)).fetchone()
    if revision:
        doc=json.loads(revision[0])
        initial.update({k:doc.get(k,'') for k in ('name','scope','outcome','excluded','conditions','criteria','model','currency','cap_expenses','default_billable')})
        initial.update(replaces=revision['id'],cap=doc['cap']/100 if doc.get('cap') is not None else '')
        for i,line in enumerate(doc['lines'],1):
            initial.update({f'line{i}':line['label'],f'qty{i}':line['qty'],f'rate{i}':line['unit']/100})
    follow=db.execute("""SELECT r.payload FROM entries r JOIN engagements e ON e.id=r.engagement
        JOIN grants a ON a.engagement=e.id WHERE a.user=? AND r.id=? AND e.client=? AND r.kind='Follow-up'""",(g.user['id'],request.args.get('follow'),client)).fetchone()
    if follow:
        record=json.loads(follow[0])
        initial.update(name=record['routine'],scope=record['next'],outcome=record['criteria'])
    return dict(people=rows('people'),inquiries=rows('inquiries'),initial=initial,
                presets=db.execute('SELECT id,name FROM presets ORDER BY name').fetchall(),
                blueprints=db.execute('SELECT id FROM blueprints WHERE user=?',(g.user['id'],)).fetchall())


def register(app,need,context,allowed):
    @app.before_request
    def retry():
        if request.method!='POST' or not g.user or request.endpoint not in {
                'practice_write','intake','proposal','time','adjust','snapshot','account_access'}:
            return
        if (request.view_args or {}).get('e'):context(request.view_args['e'])
        key=request.form.get('_request')
        need(key,'Reload the form to get a request identifier.')
        try: uuid.UUID(key)
        except ValueError:need(False,'Reload this form to obtain a valid request identifier.')
        fields=dict(request.form)
        fields.pop('_csrf',None)
        import hmac
        digest=hmac.new(app.secret_key.encode(),json.dumps([request.path,fields],sort_keys=True).encode(),hashlib.sha256).hexdigest()
        cached=g.db.execute('SELECT * FROM receipts WHERE user=? AND token=?',(g.user['id'],key)).fetchone()
        if cached:
            need(cached['request_hash']==digest,'The earlier version was saved. Reopen it before editing.',409)
            return redirect(cached['location'],303)
        g.receipt=(g.user['id'],key,digest)

    @app.after_request
    def save_receipt(response):
        if hasattr(g,'receipt') and response.status_code==303:
            g.db.execute('INSERT INTO receipts VALUES (?,?,?,?)',(*g.receipt,response.location))
        if request.method=='POST' and response.status_code<400 and hasattr(g,'db'):
            g.db.commit()
        return response

    @app.post('/practice/client/<int:c>')
    def intake(c):
        need(is_admin(g.db,g.user),'Practice owner required.',403)
        need(g.db.execute('SELECT 1 FROM clients WHERE id=?',(c,)).fetchone(),'Unknown client.',404)
        form=request.form
        def value(k,required=True):
            v=form.get(k,'').strip()
            need(len(v)<=2000 and (v or not required),f'Check {k}.')
            return v
        action=value('action')
        if action=='person':
            g.db.execute('INSERT INTO people(client,name,duty,contact) VALUES (?,?,?,?)',(c,value('name'),value('duty'),value('contact',False)))
        elif action=='inquiry':
            try:due=date.fromisoformat(value('due')).isoformat()
            except ValueError:need(False,'Choose a valid follow-up date.')
            status=value('status')
            need(status in ('New','In discussion','Offered','Closed'),'Choose an inquiry status.')
            fields=(value('title'),status,value('next'),due)
            if form.get('id'):
                changed=g.db.execute('UPDATE inquiries SET title=?,status=?,next=?,due=? WHERE client=? AND id=?',(*fields,c,form['id']))
                need(changed.rowcount,'Unknown inquiry.',404)
            else:g.db.execute('INSERT INTO inquiries(client,title,status,next,due) VALUES (?,?,?,?,?)',(c,*fields))
        elif action=='archive':
            state=int(form.get('state')=='archive')
            if form.get('engagement'):
                eng=context(int(form['engagement']))
                need(eng['client']==c,'Engagement unavailable.',404)
                g.db.execute('UPDATE engagements SET archived=? WHERE id=?',(state,eng['id']))
            else:g.db.execute('UPDATE clients SET archived=? WHERE id=?',(state,c))
            return redirect('/directory?status=all',303)
        else:need(False,'Unknown client action.')
        return redirect(url_for('practice',client=c),303)

    @app.get('/directory')
    def directory():
        admin=is_admin(g.db,g.user)
        items=allowed()
        clients=g.db.execute('SELECT * FROM clients ORDER BY name').fetchall() if admin else []
        term=request.args.get('q','').casefold()
        state=request.args.get('status','active')
        rows=[]
        def add(name,detail,url,c,e,archived,own_archive):
            if term not in (name+' '+detail).casefold():return
            if state!='all' and bool(archived)!=(state=='archived'):return
            rows.append(dict(name=name,detail=detail,url=url,client=c,e=e,archived=archived,own_archive=own_archive))
        for c in clients:add(c['name'],'Client',url_for('practice',client=c['id']),c['id'],None,c['archived'],c['archived'])
        for e in items:add(e['name'],e['client_name']+' · '+e['code'],f"/e/{e['id']}/Overview",e['client'],e['id'],e['archived'] or e['client_archived'],e['archived'])
        if term:
            for e in items:
                for doc in g.db.execute('SELECT id,kind,created FROM snapshots WHERE engagement=?',(e['id'],)):
                    label=f"{doc['kind']} #{doc['id']} · {doc['created'][:10]}"
                    if term in label.casefold():
                        add(label,e['client_name']+' · '+e['name'],f"/documents/{e['id']}/{doc['id']}/html",e['client'],e['id'],e['archived'] or e['client_archived'],e['archived'])
                        if rows and rows[-1]['url'].startswith('/documents/'):rows[-1]['document']=True
        return render_template('portfolio.html',eng=None,rows=rows,items=items,term=request.args.get('q',''),state=state)


    @app.route('/access/<int:e>',methods=['GET','POST'])
    def account_access(e):
        from .domain import ROLES
        from .store import add_user
        eng=context(e)
        need(is_admin(g.db,g.user) or eng['role']=='Client owner','Access management requires a client owner.',403)
        if request.method=='POST':
            form=request.form
            username=form.get('username','').strip()
            need(0<len(username)<=100,'Enter an account username.')
            row=g.db.execute('SELECT id FROM users WHERE username=?',(username,)).fetchone()
            role=form.get('role')
            need(role in ROLES,'Choose an engagement role.')
            if form.get('action')=='create':
                need(not row,'Username unavailable. Assign the existing account if authorized.',409)
                password=form.get('password','')
                name=form.get('name','').strip()
                need(12<=len(password)<=256 and 0<len(name)<=160,'Enter a name and a password of at least 12 characters.')
                user=add_user(g.db,username,name,password)
            else:
                need(row,'Account unavailable.',404)
                user=row[0]
            previous=g.db.execute('SELECT role FROM grants WHERE user=? AND engagement=?',(user,e)).fetchone()
            if previous and previous[0]=='Client owner' and role!='Client owner':
                need(g.db.execute("SELECT 1 FROM grants WHERE engagement=? AND user<>? AND role='Client owner'",(e,user)).fetchone(),'Keep a client owner assigned.')
            g.db.execute('INSERT OR REPLACE INTO grants VALUES (?,?,?)',(user,e,role))
            return redirect(url_for('account_access',e=e),303)
        staff=g.db.execute('SELECT u.name,a.role FROM users u JOIN grants a ON a.user=u.id WHERE a.engagement=?',(e,)).fetchall()
        return render_template('access.html',eng=eng,items=[eng],staff=staff,roles=ROLES)




    @app.get('/practice/client/<int:c>/billing')
    def client_billing(c):
        import csv
        import io
        import zipfile
        from .documents import download,commercial_pdf
        need(is_admin(g.db,g.user),'Practice owner required.',403)
        customer=g.db.execute('SELECT name FROM clients WHERE id=?',(c,)).fetchone()
        need(customer,'Client unavailable.',404)
        engagements=[e for e in allowed() if e['client']==c]
        selected=request.args.get('engagement','')
        need(not selected or any(str(e['id'])==selected for e in engagements),'Engagement unavailable.',404)
        first=request.args.get('first','')
        last=request.args.get('last','')
        try:
            if first:date.fromisoformat(first)
            if last:date.fromisoformat(last)
        except ValueError:need(False,'Choose valid statement end dates.')
        need(not last or not first or last>=first,'Check the date range.')
        rows=g.db.execute("""SELECT b.* FROM billing_runs b JOIN engagements e ON e.id=b.engagement
            JOIN grants a ON a.engagement=e.id WHERE a.user=? AND e.client=?
            AND (?='' OR e.id=?) AND (?='' OR b.end>=?) AND (?='' OR b.end<=?) ORDER BY b.end,b.id""",
            (g.user['id'],c,selected,selected,first,first,last,last)).fetchall()
        docs=[dict(id=r['id'],engagement=r['engagement'],doc=json.loads(r['payload'])) for r in rows]
        totals={}
        for r in docs:
            doc=r['doc']
            totals[doc['currency']]=totals.get(doc['currency'],0)+doc['total']
        if request.args.get('format')=='zip':
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
                out=io.StringIO(newline='')
                w=csv.writer(out)
                w.writerow(['Client','Engagement','Statement','From','Through','Currency','Labor','Expenses','Total','Purchasing reference'])
                for row,r in zip(rows,docs):
                    d=r['doc']
                    fields=[d['customer']['name'],d['name'],r['id'],d['first'],d['last'],d['currency'],
                            *[f"{d[k]/100:.2f}" for k in ('labor','expenses','total')],d['customer'].get('reference') or '']
                    w.writerow([("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for v in fields])
                    frozen=g.db.execute("SELECT content FROM commercial_files WHERE kind='Statement' AND record=?",(r['id'],)).fetchone()
                    z.writestr(f"statement-{r['id']}.pdf",frozen[0] if frozen else commercial_pdf(d,'Statement',r['id'],row['created']))
                z.writestr('reconciliation.csv',out.getvalue())
            return download(buf.getvalue(),'application/zip',f'Folio-client-{c}-billing.zip')
        return render_template('client_billing.html',eng=None,items=engagements,customer=customer[0],docs=docs,totals=totals)



