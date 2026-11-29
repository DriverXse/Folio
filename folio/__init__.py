import hashlib
import json
import re
import secrets
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for, Response
from werkzeug.security import check_password_hash
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

from . import ledger, local_owner
from .business import register as business_routes, profile as consultant_profile, is_admin
from .domain import AUTHORITY, GROUPS, KINDS, MANAGE, REPORTS, ROLES, SCHEMAS, STARTERS, STATUS
from .reporting import report, csv_report, section_selection
from .store import (DEFAULT_DB, ROOT, add_step, apply_structure, connect, create_engagement,
                    dependents, entries, entry, initialize, reset_steps, save_structure, steps)

VIEWS=('Overview','Work log','Contacts','Reports','Templates','Setup')
REF_TYPES={'blocker':'Blocker','verification':'Verification','condition':'Condition','open_condition':'Condition','decision':'Decision','review_plan':'Review plan'}

def need(condition,message,code=400):
    if not condition: abort(code,description=message)

def values():
    d=request.get_json(silent=True) if request.is_json else request.form.to_dict()
    need(isinstance(d,dict),'Enter a valid form.')
    need(all(isinstance(k,str) and isinstance(v,(str,int)) and len(str(v))<=(96000 if k=='logo' else 12000) for k,v in d.items()),'A field is too long or invalid.')
    return {k:str(v).strip() for k,v in d.items()}

def valid_date(value,label):
    if value:
        try: date.fromisoformat(value)
        except ValueError: abort(400,description=f'Enter a valid date for {label}.')

def starter_file(name):
    return ROOT/'starters'/(name.lower().replace(' ','-')+'.md')

def create_app(path=DEFAULT_DB):
    initialize(path)
    app=Flask(__name__)
    local_owner.register(app, need)
    @app.template_filter('prettydate')
    def prettydate(value):
        if not value: return ''
        stamp=date.fromisoformat(value)
        return f'{stamp:%b} {stamp.day}, {stamp.year}'
    with connect(path) as db:
        secret=db.execute("SELECT value FROM settings WHERE key='secret'").fetchone()[0]
    app.config.update(SECRET_KEY=secret,SESSION_COOKIE_NAME="folio_"+hashlib.sha256(str(Path(path).resolve()).encode()).hexdigest()[:12],SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE='Strict',
                      TRUSTED_HOSTS=['127.0.0.1','localhost','[::1]'],MAX_CONTENT_LENGTH=160000,PERMANENT_SESSION_LIFETIME=timedelta(hours=10))

    @app.before_request
    def setup():
        g.db=connect(path)
        g.user=g.db.execute('SELECT id,name,username,generation FROM users WHERE id=?',(session.get('user'),)).fetchone()
        if g.user and g.user['generation']!=session.get('generation',0):
            session.clear()
            g.user=None
        g.csrf=session.setdefault('csrf',secrets.token_urlsafe(24))
        if request.endpoint=='static': return
        if request.method=='POST':
            token=request.headers.get('X-CSRF-Token') or request.form.get('_csrf','')
            need(secrets.compare_digest(token,g.csrf),'Your session changed. Reload and try again.',403)
            g.db.execute('BEGIN IMMEDIATE')
        if request.endpoint=='owner':
            return
        if not g.user and request.method=='GET' and not request.path.startswith('/api/') and not g.db.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            return redirect('/owner/setup')
        if not g.user and request.endpoint!='login':
            if request.path.startswith('/api/') or request.method=='POST': abort(401)
            return redirect(url_for('login'))

    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
              'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})
        if request.endpoint=='saved' and request.view_args.get('fmt')=='html':
            response.headers['Content-Security-Policy']="default-src 'none'; img-src data:; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.teardown_request
    def close(error):
        if hasattr(g,'db'):g.db.close()

    @app.errorhandler(HTTPException)
    def failed(err):
        if request.path.startswith('/api/') or request.method=='POST' and request.headers.get('Accept')=='application/json':
            return jsonify(error=err.description),err.code
        return render_template('error.html',error=err),err.code

    def allowed():
        return g.db.execute('SELECT e.*,c.archived AS client_archived,c.name AS client_name,gr.role FROM engagements e JOIN clients c ON c.id=e.client JOIN grants gr ON gr.engagement=e.id WHERE gr.user=? ORDER BY c.name,e.id',(g.user['id'],)).fetchall()

    def context(e):
        eng=g.db.execute('SELECT e.*,c.archived AS client_archived,c.name AS client_name,gr.role FROM engagements e JOIN clients c ON c.id=e.client JOIN grants gr ON gr.engagement=e.id WHERE e.id=? AND gr.user=?',(e,g.user['id'])).fetchone()
        need(eng,'Engagement unavailable.',404)
        return eng

    from . import documents, practice_tools
    documents.register(app,need,context)
    practice_tools.register(app,need,context,allowed)

    @app.context_processor
    def common():
        return dict(uid=lambda:uuid.uuid4().hex,views=VIEWS,schemas=SCHEMAS,groups=GROUPS,reports=REPORTS,
                    workspace_admin=is_admin(g.db,g.user),authority=AUTHORITY,manage=MANAGE,kinds=KINDS,statuses=STATUS,starter_names=STARTERS,ref_types=REF_TYPES)

    @app.route('/login',methods=['GET','POST'])
    def login():
        if request.method=='GET':return render_template('login.html')
        d=values()
        account=g.db.execute('SELECT * FROM users WHERE username=?',(d.get('username'),)).fetchone()
        if not account or not check_password_hash(account['password'],d.get('password','')):
            return render_template('login.html',error='Check your username and password.'),401
        session.clear()
        session.update(user=account['id'],generation=account['generation'],csrf=secrets.token_urlsafe(24))
        session.permanent=True
        return redirect('/')

    @app.post('/logout')
    def logout():
        session.clear()
        return redirect('/login')

    @app.get('/')
    def home():
        visible=[e for e in allowed() if not e['archived'] and not e['client_archived']]
        visible.sort(key=lambda e:e['id']!=session.get('last_engagement'))
        if not visible and is_admin(g.db,g.user):return redirect('/practice')
        return redirect(f"/e/{visible[0]['id']}/Overview") if visible else render_template('directory.html',items=[],eng=None)

    @app.get('/clients')
    def clients():
        return render_template('directory.html',items=allowed(),eng=None)

    @app.get('/api/search')
    def search():
        term=request.args.get('q','').casefold()
        hits=[]
        for eng in allowed():
            for s in steps(g.db,eng['id']):
                if term in ' '.join([s['title'],s['owner'],s['routine'],s['location']]).casefold():
                    hits.append(dict(engagement=eng['id'],client=eng['client_name'],title=s['title'],url=f"/e/{eng['id']}/step/{s['id']}"))
            for r in visible_facts(eng):
                if term in ' '.join(str(v) for v in r['data'].values()).casefold():
                    hits.append(dict(engagement=eng['id'],client=eng['client_name'],title=f"{r['kind']} #{r['id']}",url=f"/e/{eng['id']}/record/{r['id']}"))
        return jsonify(hits)

    @app.get('/api/e/<int:e>')
    def api_engagement(e):
        eng=context(e)
        return jsonify(engagement=dict(eng),steps=steps(g.db,e),entries=visible_facts(eng))

    def visible_facts(eng):
        privileged=eng['role'] in MANAGE
        facts=[]
        for fact in entries(g.db,eng['id']):
            fact.pop('payload',None)
            if fact['data'].get('internal_only') and not is_admin(g.db,g.user):continue
            if not privileged:
                for key in ('private_note','reference'):fact['data'].pop(key,None)
            facts.append(fact)
        return facts

    def page(e,view,selected=None,record=None):
        eng=context(e)
        session['last_engagement']=e
        need(view in VIEWS,'Page unavailable.',404)
        items=steps(g.db,e)
        facts=visible_facts(eng)
        done={str(r['data']['condition']) for r in facts if r['kind']=='Condition closure'}
        open_conditions=[r for r in facts if r['kind']=='Condition' and str(r['id']) not in done]
        blueprints=g.db.execute('SELECT id FROM blueprints WHERE user=? ORDER BY id',(g.user['id'],)).fetchall()
        filters={k:request.args.get(k,'') for k in ('location','routine','owner')}
        visible=[s for s in items if all(not v or s[k]==v for k,v in filters.items())]
        finished={s['id'] for s in items if s['status'] in ('Done','Skipped')}
        action=next((s for state in ('Next','Underway','Planned') for s in visible if s['status']==state and (not s['depends'] or s['depends'] in finished)),None)
        form=request.args.get('form','')
        if form and form not in SCHEMAS and form not in ('Add step','New engagement'):abort(404)
        starter=request.args.get('starter','')
        need(not starter or starter in STARTERS,'Unknown starter.',404)
        body=''
        if starter:
            edit=g.db.execute('SELECT body FROM starter_edits WHERE engagement=? AND name=?',(e,starter)).fetchone()
            body=edit[0] if edit else starter_file(starter).read_text(encoding='utf-8')
        report_type=request.args.get('type','Status')
        need(report_type in REPORTS,'Unknown report type.')
        return render_template('workspace.html',eng=eng,items=allowed(),view=view,steps=items,visible=visible,
            budget=ledger.totals(g.db,e) if is_admin(g.db,g.user) else {},filters=filters,next_step=action,selected=selected,record=record,affected=dependents(items,selected['id']) if selected else [],
            resolved_blockers={int(r['data']['blocker']) for r in facts if r['kind']=='Blocker resolution'},facts=facts,open_conditions=open_conditions,form=form,blueprints=blueprints,starter=starter,body=body,
            selected_sections=section_selection(eng,report_type),report_type=report_type)

    @app.get('/e/<int:e>/<view>')
    def workspace(e,view):
        return page(e,view)

    @app.get('/e/<int:e>/step/<int:s>')
    def step_view(e,s):
        context(e)
        item=g.db.execute('SELECT * FROM steps WHERE engagement=? AND id=?',(e,s)).fetchone()
        need(item,'Step unavailable.',404)
        return page(e,'Overview',dict(item))

    @app.get('/e/<int:e>/record/<int:r>')
    def record_view(e,r):
        eng=context(e)
        item=next((x for x in visible_facts(eng) if x['id']==r),None)
        need(item,'Record unavailable.',404)
        return page(e,'Work log',record=item)

    @app.get('/e/<int:e>/report')
    @app.get('/api/e/<int:e>/report')
    def preview(e):
        eng=context(e)
        kind=request.args.get('type','Status')
        audience=request.args.get('audience','External')
        fmt=request.args.get('format','html')
        need(kind in REPORTS and audience in ('External','Internal') and fmt in ('html','json','csv'),'Unknown report option.')
        need(audience!='Internal' or eng['role'] in MANAGE,'Internal report access required.',403)
        sections=section_selection(eng,kind)
        doc=report(g.db,eng,eng['client_name'],kind,audience,sections)
        sender=consultant_profile(g.db)
        if sender:
            doc['sender']=sender
            doc['sections']={'Prepared by':[{k.replace('_',' ').title():v for k,v in sender.items() if v and k!='logo'}],**doc['sections']}
        if fmt=='html':return render_template('report.html',doc=doc,e=e)
        body=json.dumps(doc,ensure_ascii=False,indent=2) if fmt=='json' else csv_report(doc)
        label=secure_filename(eng['client_name'])[:80] or 'Client'
        return Response(body,mimetype='application/json' if fmt=='json' else 'text/csv',headers={'Content-Disposition':f'attachment; filename="Folio-{label}-{e}-{kind}-{audience}.{fmt}"'})

    def validate_record(e,kind,d,eng):
        data={}
        for k,label,control,required in SCHEMAS[kind]:
            v=d.get(k,'')
            need(v or not required,f'Enter {label.lower()}.')
            if not v:continue
            if isinstance(control,tuple):need(v in control,f'Invalid {label.lower()}.')
            elif control=='number':need(v.isascii() and v.isdigit() and int(v[:12])<=1000000 and len(v)<=7,'Enter minutes between 0 and 1,000,000.')
            elif control=='date':valid_date(v,label)
            elif control=='datetime-local':
                try:datetime.fromisoformat(v)
                except ValueError:abort(400,description=f'Invalid {label.lower()}.')
            elif control=='url':
                try:p=urlsplit(v); valid=p.scheme in ('http','https') and bool(p.hostname) and p.username is None
                except ValueError:valid=False
                need(valid,'Use an approved HTTP or HTTPS reference without credentials.')
            elif control in REF_TYPES:
                row=g.db.execute('SELECT * FROM entries WHERE engagement=? AND id=? AND kind=?',(e,v,REF_TYPES[control])).fetchone()
                need(row,f'Choose a {label.lower()} from this engagement.')
                if control=='open_condition':
                    need(not any(str(x['data']['condition'])==v for x in entries(g.db,e) if x['kind']=='Condition closure'),'Condition already closed.',409)
            data[k]=v
        if kind=='Blocker resolution':
            previous=g.db.execute('SELECT payload FROM entries WHERE engagement=? AND id=?',(e,data['blocker'])).fetchone()
            need(json.loads(previous[0])['state']=='Open' and not g.db.execute("SELECT 1 FROM entries WHERE engagement=? AND kind='Blocker resolution' AND json_extract(payload,'$.blocker')=?",(e,data['blocker'])).fetchone(),'This blocker is already resolved.',409)
        if kind=='Agreement change':
            decision=g.db.execute("SELECT payload FROM entries WHERE id=? AND engagement=? AND kind='Decision'",(data['decision'],e)).fetchone()
            need(decision and json.loads(decision[0])['state']=='Approved','Select an approved client decision.')
            need(not data.get('cost') or re.fullmatch(r'-?[0-9]{1,10}',data['cost']),'Enter the agreed change in minor currency units.')
        if kind=='Acceptance' or kind=='Decision' and data['state'] in ('Approved','Declined'):
            need(eng['role'] in AUTHORITY,'Client decision authority required.',403)
        if kind=='Acceptance' and data['state']=='Accepted with conditions':need(data.get('condition'),'Select a condition.')
        if kind=='Verification':
            need(data['result'] in {'Live test':('Passed','Failed'),'Walkthrough':('Discussed',),'Not tested':('Untested',)}[data['method']],'Choose a result that matches the method.')
            if data.get('retest'):
                prior=json.loads(g.db.execute('SELECT payload FROM entries WHERE id=? AND engagement=?',(data['retest'],e)).fetchone()[0])
                need(all(prior[k]==data[k] for k in ('location','routine')),'Retest the same routine at the same location.')
        if kind=='Review plan':
            routines=[data[k].casefold() for k in ('first','second','third') if data.get(k)]
            need(len(set(routines))==len(routines),'Select distinct routines.')
        if kind=='Follow-up':
            plan=json.loads(g.db.execute('SELECT payload FROM entries WHERE engagement=? AND id=?',(e,data['plan'])).fetchone()[0])
            need(data['routine'].casefold() in [plan.get(k,'').casefold() for k in ('first','second','third')],'Select a routine from the review plan.')
        return data

    @app.post('/api/e/<int:e>/<action>')
    def mutate(e,action):
        eng=context(e)
        d=values()
        token=d.get('_request','')
        fingerprint=hashlib.sha256(json.dumps({k:v for k,v in d.items() if not k.startswith('_')},sort_keys=True).encode()).hexdigest()
        need(re.fullmatch('[a-zA-Z0-9-]{12,80}',token),'Reload the form to get a request identifier.')
        cached=g.db.execute('SELECT result FROM requests WHERE user=? AND token=?',(g.user['id'],token)).fetchone()
        if cached:
            result=json.loads(cached[0])
            need(result['origin']==[e,action],'Request identifier already used.',409)
            need(result.get('fingerprint',fingerprint)==fingerprint,'The earlier version was saved. Reopen the workspace to review it before making another change.',409)
            return jsonify(result)
        dest=f'/e/{e}/Overview'
        ident=None
        if action=='record':
            kind=d.get('kind')
            need(kind in SCHEMAS,'Unknown record type.')
            data=validate_record(e,kind,d,eng)
            ident=entry(g.db,e,kind,g.user['id'],data)
            if kind=='Work log':
                amount=d.get('charge') or '0'
                need(amount.isdigit() and len(amount)<8 and int(amount)<=int(data.get('active','0')),'Billable minutes must fit within active time.')
                need(not int(amount) or is_admin(g.db,g.user),'Practice owner required to allocate billable time.',403)
                ledger.work_charge(g.db,e,g.user['id'],ident,data,int(amount))
            dest=f'/e/{e}/'+('Contacts' if kind=='Contact' else 'Work%20log')
        elif action=='step':
            sid=d.get('id')
            need(d.get('title') and d.get('status') in STATUS and d.get('kind') in KINDS,'Enter a step title, structure type and status.')
            valid_date(d.get('due'),'needed by')
            dep=d.get('depends') or None
            items=steps(g.db,e)
            if dep:
                need(any(str(s['id'])==dep for s in items),'Choose a dependency in this engagement.')
                dep=int(dep)
                parent=next(s for s in items if s['id']==dep)
                need(parent['owner'] and parent['due'],'Give the prerequisite an owner and needed-by date first.')
            if sid:
                old=next((s for s in items if str(s['id'])==sid),None)
                need(old,'Step unavailable.',404)
                need(str(old['revision'])==d.get('revision'),'This step changed. Reopen it to see the latest version.',409)
                impact=dependents(items,old['id'])
                need(dep!=old['id'] and dep not in [s['id'] for s in impact],'Dependencies must be acyclic.')
                if impact:need(d.get('owner') and d.get('due'),'Dependent work needs an owner and date.')
                pos=d.get('position',str(old['position']))
                need(pos.isdigit() and len(pos)<8 and 1<=int(pos)<=len(items),'Choose a valid position.')
                changed=d.get('due','')!=old['due'] or int(pos)!=old['position'] or dep!=old['depends'] or d['status']=='Skipped'
                if changed:need(d.get('reason'),'Record why the plan moved.')
                fields=('title','kind','detail','location','routine','owner','due','status','fallback')
                g.db.execute('UPDATE steps SET '+','.join(k+'=?' for k in fields)+',depends=?,revision=revision+1 WHERE id=? AND engagement=?',(*(d.get(k,'') for k in fields),dep,sid,e))
                if int(pos)!=old['position']:
                    order=[s['id'] for s in items if s['id']!=old['id']]
                    order.insert(int(pos)-1,old['id'])
                    g.db.executemany('UPDATE steps SET position=?,revision=revision+1 WHERE id=? AND position<>?',[(i,x,i) for i,x in enumerate(order,1)])
                entry(g.db,e,'Step change',g.user['id'],dict(summary=d['title'],original=old['original'],previous=old['due'],revised=d.get('due',''),previous_status=old['status'],status=d['status'],previous_position=old['position'],position=pos,reason=d.get('reason',''),decision=d.get('decision',''),affected=', '.join(s['title'] for s in impact),previous_owner=old['owner'],owner=d.get('owner','')))
                ident=old['id']
            else:ident=add_step(g.db,e,dict(d,depends=dep))
        elif action=='save-template':
            structure=save_structure(steps(g.db,e))
            need(structure,'Add at least one step first.')
            ident=g.db.execute('INSERT INTO blueprints(user,structure) VALUES (?,?)',(g.user['id'],json.dumps(structure))).lastrowid
            dest=f'/e/{e}/Templates'
        elif action=='engagement':
            need(eng['role'] in MANAGE,'Engagement management access required.',403)
            need(d.get('name') and d.get('scope') and d.get('outcome'),'Enter the engagement name, scope and outcome.')
            for k in ('start','end'):valid_date(d.get(k),k)
            need(not d.get('end') or not d.get('start') or d['end']>=d['start'],'End must be on or after start.')
            ident=create_engagement(g.db,eng['client'],d)
            source=d.get('source','Blank')
            if source=='30-Day IT Reset':reset_steps(g.db,ident)
            elif source!='Blank':
                row=g.db.execute('SELECT structure FROM blueprints WHERE user=? AND id=?',(g.user['id'],source)).fetchone()
                need(row,'Template unavailable.',404)
                apply_structure(g.db,ident,json.loads(row[0]))
            g.db.execute('INSERT INTO grants VALUES (?,?,?)',(g.user['id'],ident,eng['role']))
            dest=f'/e/{ident}/Overview'
        elif action=='sections':
            sections=d.get('sections','').split('|')
            need(all(s in GROUPS for s in sections),'Select report sections.')
            kind=d.get('type','Status')
            need(kind in REPORTS,'Unknown report type.')
            settings={r:section_selection(eng,r) for r in REPORTS}
            settings[kind]=sections
            g.db.execute('UPDATE engagements SET sections=? WHERE id=?',(json.dumps(settings),e))
            dest=f'/e/{e}/Reports?type={kind}'
        elif action=='starter':
            need(d.get('name') in STARTERS and d.get('body'),'Choose a starter and enter its text.')
            g.db.execute('INSERT OR REPLACE INTO starter_edits VALUES (?,?,?)',(e,d['name'],d['body']))
            dest=f'/e/{e}/Templates'
        elif action=='revoke':
            need(eng['role']=='Client owner','Client owner required.',403)
            n=g.db.execute("DELETE FROM grants WHERE engagement=? AND role='Temporary consultant' AND user=(SELECT id FROM users WHERE username=?)",(e,d.get('username'))).rowcount
            need(n,'Consultant assignment unavailable.',404)
            dest=f'/e/{e}/Setup'
        else:abort(404)
        result=dict(id=ident,url=dest,origin=[e,action],fingerprint=fingerprint)
        g.db.execute('INSERT INTO requests VALUES (?,?,?)',(g.user['id'],token,json.dumps(result)))
        g.db.commit()
        return jsonify(result)
    business_routes(app, need, values, context)
    return app








