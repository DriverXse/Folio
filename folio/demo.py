import json
import secrets
from pathlib import Path
from .store import add_user, create_engagement, add_step, entry, reset_steps

def seed(db, passwords=None):
    """Return new credentials only to the local caller; refuse nonempty databases."""
    if db.execute('SELECT 1 FROM users UNION SELECT 1 FROM clients LIMIT 1').fetchone():
        raise ValueError('Demo setup requires an empty installation.')
    users={}
    credentials={}
    for username,name in [('consultant','Morgan Ellis'),('bramwell','Alex Reed'),('northline','Robin Park'),('approver','Casey Bell'),('operator','Jo Finch'),('unassigned','Avery Lane')]:
        password=passwords or secrets.token_urlsafe(16)
        credentials[username]=password
        users[username]=add_user(db,username,name,password)
    a=db.execute('INSERT INTO clients(name) VALUES (?)',('Bramwell Works',)).lastrowid
    b=db.execute('INSERT INTO clients(name) VALUES (?)',('Northline Cooperative',)).lastrowid
    e=create_engagement(db,a,dict(name='Support workflow review',scope='Review intake, triage and escalation for the support desk.',outcome='One clear route for urgent requests',lead='Alex Reed',locations='Service desk',start='2026-11-28',end='2026-11-28'))
    db.execute('UPDATE engagements SET code=? WHERE id=?',('BW–014',e))
    f=create_engagement(db,b,dict(name='Two-site operations reset',scope='Verify the service routine at Harbor and Ridge.',outcome='A deputy can run the routine at both sites.',lead='Robin Park',locations='Harbor, Ridge',start='2026-11-02',end='2026-12-01'))
    g=create_engagement(db,b,dict(name='Winter inventory review',scope='Check the winter asset list.',outcome='Confirm inventory ownership.',lead='Robin Park',locations='Harbor',start='2026-12-03',end='2026-12-04'))
    for eid,grants in [(e,{'consultant':'Temporary consultant','bramwell':'Client owner'}),(f,{'consultant':'Temporary consultant','northline':'Client owner','approver':'Approver','operator':'Operator'}),(g,{'northline':'Client owner'})]:
        db.executemany('INSERT INTO grants VALUES (?,?,?)',[(users[u],eid,r) for u,r in grants.items()])
    routing=None
    for title,kind,detail,status in [
        ('Map where requests come in','Map intake','Intake channels recorded','Done'),
        ('Agree how urgent issues are routed','Define routing','Support lead','Next'),
        ('Confirm who covers the shared inbox','Confirm coverage','Waiting for Alex Reed','With client'),
        ('Try the routing rules on sample tickets','Test routine','After agreement on urgent issues','Planned'),
        ('Hand over the support routine','Hand over','Summary, owner and next steps','Planned')]:
        sid=add_step(db,e,dict(title=title,kind=kind,detail=detail,status=status,owner='Alex Reed',routine='Support intake',location='Service desk',due='2026-11-28',depends=routing if kind=='Test routine' else None))
        if kind=='Define routing': routing=sid
    actor=users['consultant']
    entry(db,e,'Contact',actor,dict(name='Alex Reed',role='Support lead',duty='Decision authority',location='Service desk'))
    entry(db,e,'Work log',actor,dict(summary='Mapped email and phone intake',routine='Support intake',location='Service desk',occurred='2026-11-28T09:30',zone='America/New_York',active='35',waiting='10',ticket='BW-210',remaining='Agree the urgent route.',reference='https://bramwell.example.invalid/tickets/210',private_note='Internal fixture BRAMWELL-SEALED'))
    reset_steps(db,f)
    tasks=db.execute('SELECT id FROM steps WHERE engagement=? ORDER BY position',(f,)).fetchall()
    for i,(title,site,status) in enumerate([('Confirm Harbor access','Harbor','Done'),('Verify Harbor restart','Harbor','Done'),('Reserve Ridge test window','Ridge','With client'),('Review Ridge instructions','Ridge','Underway')]):
        db.execute('UPDATE steps SET title=?,location=?,status=?,owner=?,routine=?,original=?,due=? WHERE id=?',(title,site,status,'Robin Park','Service restart','2026-11-05','2026-11-08' if i==0 else '2026-11-05',tasks[i][0]))
    entry(db,f,'Step change',actor,dict(summary='Confirm Harbor access',original='2026-11-05',previous='2026-11-05',revised='2026-11-08',reason='Site access arrived late',decision='Access coordinator confirmed revised date'))
    entry(db,f,'Contact',actor,dict(name='Jo Finch',role='Site operator',duty='Deputy',covers='Robin Park',location='Ridge'))
    base=dict(routine='Service restart',operator='Site operator',source='Routine checklist',assistance='Independent',expected='Service returns to ready',reference='https://northline.example.invalid/runbook',private_note='Internal fixture NORTHLINE-SEALED')
    failed=entry(db,f,'Verification',actor,dict(base,location='Harbor',method='Live test',result='Failed',observed='Service stayed paused'))
    passed=entry(db,f,'Verification',actor,dict(base,location='Harbor',method='Live test',result='Passed',observed='Service returned to ready',retest=str(failed)))
    entry(db,f,'Verification',actor,dict(base,location='Ridge',method='Walkthrough',result='Discussed',observed='Steps discussed. No test window.'))
    entry(db,f,'Condition',actor,dict(summary='Ridge live test outstanding',location='Ridge',owner='Jo Finch',due='2026-12-04',criteria='Deputy observes the ready state in a live test',next='Reserve the Ridge maintenance window'))
    entry(db,f,'Acceptance',users['approver'],dict(verification=str(passed),summary='Harbor restart only',state='Accepted'))
    entry(db,f,'Vendor update',actor,dict(summary='Supplier closed its service request',state='Closed',ticket='NC-220',location='Ridge'))
    if db.execute('PRAGMA user_version').fetchone()[0]>=5:
        from .ledger import work_charge
        for r in db.execute("SELECT * FROM entries WHERE kind='Work log'"):
            work_charge(db,r['engagement'],r['actor'],r['id'],json.loads(r['payload']),0)
    return credentials

