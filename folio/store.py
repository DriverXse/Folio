import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from werkzeug.security import generate_password_hash
from .domain import GROUPS, KINDS, RESET

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / 'data' / 'folio.sqlite3'

class Connection(sqlite3.Connection):
    def __exit__(self, *error):
        try:
            return super().__exit__(*error)
        finally:
            self.close()

def connect(path):
    db = sqlite3.connect(path, timeout=10, factory=Connection)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db

def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as db:
        if db.execute('PRAGMA user_version').fetchone()[0] > 5:
            raise ValueError('This database requires a newer version of Folio.')
        for migration in sorted((ROOT/'folio/migrations').glob('*.sql')):
            if int(migration.stem) > db.execute('PRAGMA user_version').fetchone()[0]:
                db.executescript('BEGIN IMMEDIATE;\n'+migration.read_text(encoding='utf-8-sig')+'\nCOMMIT;')
        db.execute('INSERT OR IGNORE INTO settings VALUES (?,?)',('secret',secrets.token_hex(32)))

def add_user(db, username, name, password):
    return db.execute('INSERT INTO users(username,name,password) VALUES (?,?,?)',(username,name,generate_password_hash(password))).lastrowid

def create_engagement(db, client, data):
    code = 'FL-'+secrets.token_hex(3).upper()
    return db.execute('INSERT INTO engagements(client,name,scope,outcome,lead,locations,start,end,code,sections) VALUES (?,?,?,?,?,?,?,?,?,?)',
        (client,*(data.get(k,'') for k in ('name','scope','outcome','lead','locations','start','end')),code,json.dumps(list(GROUPS)))).lastrowid

def add_step(db,e,data):
    pos = db.execute('SELECT coalesce(max(position),0)+1 FROM steps WHERE engagement=?',(e,)).fetchone()[0]
    fields = ('title','kind','detail','location','routine','owner','due','due','status')
    return db.execute('INSERT INTO steps(engagement,title,kind,detail,location,routine,owner,original,due,status,position,depends,fallback) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (e,*(data.get(k,'') for k in fields),pos,data.get('depends') or None,data.get('fallback',''))).lastrowid

def entry(db,e,kind,actor,data):
    return db.execute('INSERT INTO entries(engagement,kind,actor,created,payload) VALUES (?,?,?,?,?)',
        (e,kind,actor,datetime.now(timezone.utc).isoformat(timespec='seconds'),json.dumps(data,ensure_ascii=False))).lastrowid

def entries(db,e):
    rows=db.execute('SELECT entries.*,users.name AS author FROM entries JOIN users ON users.id=actor WHERE engagement=? ORDER BY entries.id DESC',(e,))
    return [dict(dict(r),data=json.loads(r['payload'])) for r in rows]

def steps(db,e):
    return [dict(r) for r in db.execute('SELECT * FROM steps WHERE engagement=? ORDER BY position,id',(e,))]

def reset_steps(db,e):
    for i,title in enumerate(RESET):
        add_step(db,e,dict(title=title,kind=KINDS[5+i%5],status='Planned'))

def dependents(items,step):
    found=set()
    pending=[step]
    while pending:
        parent=pending.pop()
        for item in items:
            if item['depends']==parent and item['id'] not in found:
                found.add(item['id'])
                pending.append(item['id'])
    return [s for s in items if s['id'] in found]

def save_structure(items):
    index={s['id']:i for i,s in enumerate(items)}
    return [{'kind':s['kind'],'after':index.get(s['depends'])} for s in items]

def apply_structure(db,e,structure):
    ids=[add_step(db,e,{'title':s['kind'],'kind':s['kind'],'status':'Planned'}) for s in structure]
    for i,s in enumerate(structure):
        if s['after'] is not None:
            db.execute('UPDATE steps SET depends=? WHERE id=?',(ids[s['after']],ids[i]))


