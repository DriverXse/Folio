"""Commercial facts associated with work, using integer minor currency units."""
import json
from decimal import Decimal, ROUND_HALF_UP


def agreement(db,e):
    row=db.execute("SELECT payload FROM quotes WHERE engagement=? AND state='Accepted'",(e,)).fetchone()
    return json.loads(row[0]) if row else {}


def rate_for(db,e,day,terms,line=0):
    row=db.execute('SELECT unit FROM rate_history WHERE engagement=? AND day<=? ORDER BY day DESC LIMIT 1',(e,day)).fetchone()
    if row:return row[0]
    return terms['lines'][line]['unit'] if terms.get('lines') else None


def work_charge(db,e,user,ident,data,minutes,line=0):
    day=data['occurred'][:10]
    terms=agreement(db,e)
    rate=rate_for(db,e,day,terms,line)
    db.execute("""INSERT INTO time_records(engagement,user,day,kind,label,minutes,cents,billable,work_entry,unit)
                  VALUES (?,?,?,'Work',?,?,0,?,?,?)""",
               (e,user,day,data['summary'],minutes,int(minutes>0),ident,rate))


def extended(minutes,unit):
    return int((Decimal(minutes)*unit/60).quantize(Decimal('1'),rounding=ROUND_HALF_UP))


def approved_delta(db,e):
    rows=db.execute("SELECT payload FROM entries WHERE engagement=? AND kind='Agreement change'",(e,))
    return sum(int(json.loads(r[0]).get('cost') or 0) for r in rows)


def totals(db,e):
    terms=agreement(db,e)
    runs=[json.loads(r[0]) for r in db.execute('SELECT payload FROM billing_runs WHERE engagement=?',(e,))]
    records=db.execute('SELECT * FROM time_records WHERE engagement=?',(e,)).fetchall()
    posted=sum(x['total'] for x in runs)
    pending=0
    active=0
    waiting=0
    for row in db.execute("SELECT payload FROM entries WHERE engagement=? AND kind='Work log'",(e,)):
        data=json.loads(row[0])
        active+=int(data.get('active',0) or 0)
        waiting+=int(data.get('waiting',0) or 0)
    for r in records:
        if not r['billing_run'] and r['billable']:
            pending+=r['cents'] if r['kind']=='Expense' else (0 if terms.get('model')=='Fixed price' else extended(r['minutes'],r['unit'] or 0))
    budget=terms.get('cap') if terms.get('cap') is not None else terms.get('total')
    if budget is not None:budget+=approved_delta(db,e)
    excluded=0
    if terms.get('model') in ('Capped estimate','Fixed price') and not terms.get('cap_expenses'):
        excluded=sum(x['expenses'] for x in runs)+sum(r['cents'] for r in records if r['billable'] and not r['billing_run'])
    estimate_minutes=sum(Decimal(x['qty'])*60 for x in terms.get('lines',[])) if terms.get('model') in ('Hourly','Capped estimate') else None
    return dict(estimated_minutes=estimate_minutes,terms=terms,posted=posted,pending=pending,remaining=None if budget is None else budget-posted-pending+excluded,
                active=active,waiting=waiting,minutes=sum(r['minutes'] for r in records if r['billable']))



