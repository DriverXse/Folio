"""Launch only this extracted workspace. Ctrl+C closes its Waitress listener."""
import argparse
import json
import msvcrt
import os
import secrets
import sys
import time
import threading
import webbrowser
from pathlib import Path
from waitress import create_server
from folio import create_app
from folio.demo import seed
from folio.store import connect,initialize
from folio.backup import backup,restore

ROOT=Path(__file__).resolve().parent

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--demo',action='store_true')
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--port',type=int)
    parser.add_argument('--stop',action='store_true')
    parser.add_argument('--backup',action='store_true')
    parser.add_argument('--restore',action='store_true')
    args=parser.parse_args()
    folder=ROOT/('demo-data' if args.demo else 'data')
    folder.mkdir(exist_ok=True)
    db=folder/'folio.sqlite3'
    marker=folder/'running.local'
    stop=folder/'stop.local'
    if args.stop:
        if marker.exists():stop.write_text(marker.read_text(encoding='ascii'),encoding='ascii')
        else:print('This copy is already stopped.')
        return
    if args.backup:
        target=ROOT/'backups'/time.strftime('Folio-%Y%m%d-%H%M%S.folio')
        backup(db,target)
        print('Verified local backup:',target)
        return
    if args.restore:
        source=Path(input('Full path to the local backup file: ').strip().strip('"'))
        target=ROOT/'recovery'/time.strftime('%Y%m%d-%H%M%S')/'folio.sqlite3'
        restore(source,target)
        print('Verified separate database:',target)
        return
    with (folder/'instance.lock').open('a+b') as lock:
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError('This copy is already running. Use its existing browser tab.')
        fresh=not db.exists()
        if not fresh:
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as old:
                version=old.execute('PRAGMA user_version').fetchone()[0]
            if 0<version<5:
                backup(db,ROOT/'backups'/f'pre-v{version}-{secrets.token_hex(4)}.folio')
        initialize(db)
        if args.demo and fresh:
            with connect(db) as conn:
                passwords=seed(conn)
                conn.execute("INSERT INTO workspace_admins SELECT id FROM users WHERE username='consultant'")
                with (folder/'demo-access.local').open('x') as f:json.dump(passwords,f,indent=2)
        server=create_server(create_app(db),host='127.0.0.1',port=args.port if args.port is not None else (18767 if args.demo else 18766),threads=4,ident='Folio')
        url='http://127.0.0.1:'+str(server.effective_port)+'/'
        print('Folio at '+url,flush=True)
        if args.demo:print('Fictional sign-in details:',folder/'demo-access.local',flush=True)
        print('Press Ctrl+C in this window to stop this copy.',flush=True)
        if not args.no_browser:webbrowser.open(url)
        nonce=secrets.token_hex(24)
        marker.write_text(nonce,encoding='ascii')
        worker=threading.Thread(target=server.run,daemon=True)
        worker.start()
        try:
            while worker.is_alive():
                if stop.exists() and stop.read_text(encoding='ascii')==nonce:break
                worker.join(.2)
        finally:
            server.task_dispatcher.shutdown(cancel_pending=False,timeout=15)
            server.close()
            marker.unlink(missing_ok=True)
            stop.unlink(missing_ok=True)
if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:pass
    except (OSError,ValueError) as exc:sys.exit(str(exc))



