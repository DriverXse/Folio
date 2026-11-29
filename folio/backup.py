"""Versioned full-local backup; never extract a bundle into a running workspace."""
import hashlib
import json
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path


def validate(db):
    version=db.execute('PRAGMA user_version').fetchone()[0]
    if version not in (1,2,3,4,5):raise ValueError('Unsupported Folio schema version.')
    if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('Database failed integrity checks.')
    if not db.execute("SELECT 1 FROM settings WHERE key='secret'").fetchone():
        raise ValueError('Invalid Folio database.')
    return version


def copy_database(source,target):
    if not source.is_file():raise ValueError('Source database unavailable.')
    target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('xb'):pass
    try:
        with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(target)) as dst:
            validate(src)
            src.backup(dst)
            validate(dst)
    except BaseException:
        target.unlink()
        raise


def backup(source,target):
    if target.suffix.lower()!='.folio':
        return copy_database(source,target)
    with tempfile.TemporaryDirectory() as tmp:
        frozen=Path(tmp)/'workspace.db'
        copy_database(source,frozen)
        with frozen.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
        with closing(sqlite3.connect(frozen)) as db:version=validate(db)
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('xb') as out:
            with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
                z.write(frozen,'workspace.db')
                z.writestr('manifest.json',json.dumps(dict(format='folio-local-backup',version=1,schema=version,sha256=digest)))
        with tempfile.TemporaryDirectory() as check:restore(target,Path(check)/'verified.db')


def restore(source,target):
    if not zipfile.is_zipfile(source):
        return copy_database(source,target)
    with zipfile.ZipFile(source) as z,tempfile.TemporaryDirectory() as tmp:
        if sorted(z.namelist())!=['manifest.json','workspace.db']:raise ValueError('Invalid backup inventory.')
        meta=json.loads(z.read('manifest.json'))
        if meta.get('format')!='folio-local-backup' or meta.get('version')!=1:raise ValueError('Unsupported backup format.')
        frozen=Path(tmp)/'workspace.db'
        import shutil
        with z.open('workspace.db') as raw,frozen.open('xb') as out:shutil.copyfileobj(raw,out)
        with frozen.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
        if digest!=meta['sha256']:raise ValueError('Backup checksum mismatch.')
        with closing(sqlite3.connect(frozen)) as db:
            if validate(db)!=meta['schema']:raise ValueError('Backup schema mismatch.')
        copy_database(frozen,target)


