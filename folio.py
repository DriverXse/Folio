"""Folio local administration and application entry point."""
import argparse
import getpass
import json
import os
import sqlite3
import sys
import webbrowser
import tomllib
from contextlib import closing
from pathlib import Path

from waitress import create_server
from folio import create_app
from folio.demo import seed
from folio.domain import ROLES
from folio.store import ROOT, DEFAULT_DB, connect, initialize, add_user, create_engagement

from folio.backup import backup, restore

def main():
    config=ROOT/'folio.toml'
    cfg=tomllib.loads(config.read_text(encoding='utf8')) if config.is_file() else {}
    parser=argparse.ArgumentParser(description='Folio local workspace')
    parser.add_argument('--db',type=Path,default=Path(os.environ.get('FOLIO_DB',cfg.get('database',DEFAULT_DB))))
    sub=parser.add_subparsers(dest='cmd',required=True)
    run=sub.add_parser('serve')
    run.add_argument('--port',type=int,default=cfg.get('port',8765))
    run.add_argument('--open',action='store_true',help='Open the local workspace after the server binds its port.')
    sub.add_parser('init')
    sub.add_parser('demo')
    user=sub.add_parser('user')
    user.add_argument('username')
    user.add_argument('name')
    admin=sub.add_parser('workspace-admin', help='Authorize an existing local account to administer this installation')
    admin.add_argument('username')
    client=sub.add_parser('client')
    client.add_argument('name')
    client.add_argument('--owner',required=True)
    client.add_argument('--engagement',required=True)
    client.add_argument('--scope',required=True)
    client.add_argument('--outcome',required=True)
    grant=sub.add_parser('grant')
    grant.add_argument('username')
    grant.add_argument('engagement',type=int)
    grant.add_argument('role',choices=ROLES)
    revoke=sub.add_parser('revoke')
    revoke.add_argument('username')
    revoke.add_argument('engagement',type=int)
    for command in ('backup','restore'):
        p=sub.add_parser(command)
        p.add_argument('file',type=Path)
    args=parser.parse_args()
    path=args.db.resolve()
    if args.cmd in ('backup','restore'):
        source,target=(path,args.file) if args.cmd=='backup' else (args.file,path)
        (backup if args.cmd=="backup" else restore)(source,target)
        print('Verified database copy:',target)
        return
    initialize(path)
    if args.cmd=='serve':
        server=create_server(create_app(path),host='127.0.0.1',port=args.port,threads=6,ident='Folio')
        url=f'http://127.0.0.1:{args.port}/'
        print(f'Folio at {url}',flush=True)
        if args.open:webbrowser.open(url)
        server.run()
        return
    with connect(path) as db:
        if args.cmd=='demo':
            credentials=seed(db)
            db.execute("INSERT OR IGNORE INTO workspace_admins SELECT id FROM users WHERE username='consultant'")
            destination=path.parent/'demo-access.local'
            with destination.open('x',encoding='utf-8') as f:json.dump(credentials,f,indent=2)
            print('Local demo account file:',destination)
        elif args.cmd=='user':
            password=getpass.getpass('New password (12+ characters): ')
            if len(password)<12 or password!=getpass.getpass('Confirm password: '):raise ValueError('Passwords must match and contain 12 or more characters.')
            add_user(db,args.username,args.name,password)
        elif args.cmd=='workspace-admin':
            account=db.execute('SELECT id FROM users WHERE username=?',(args.username,)).fetchone()
            if not account:raise ValueError('Unknown user.')
            db.execute('INSERT OR IGNORE INTO workspace_admins VALUES (?)',(account[0],))
        elif args.cmd in ('client','grant','revoke'):
            username=args.owner if args.cmd=='client' else args.username
            user=db.execute('SELECT id FROM users WHERE username=?',(username,)).fetchone()
            if not user:raise ValueError('Unknown user.')
            if args.cmd=='client':
                c=db.execute('INSERT INTO clients(name) VALUES (?)',(args.name,)).lastrowid
                e=create_engagement(db,c,{'name':args.engagement,'scope':args.scope,'outcome':args.outcome})
                db.execute('INSERT INTO grants VALUES (?,?,?)',(user[0],e,'Client owner'))
                print('Engagement ID:',e)
            elif args.cmd=='grant':
                db.execute('INSERT OR REPLACE INTO grants VALUES (?,?,?)',(user[0],args.engagement,args.role))
            else:
                db.execute('DELETE FROM grants WHERE user=? AND engagement=?',(user[0],args.engagement))
        print('Completed:',args.cmd)

if __name__=='__main__':
    try:main()
    except (ValueError,OSError,sqlite3.Error) as exc:sys.exit(str(exc))


