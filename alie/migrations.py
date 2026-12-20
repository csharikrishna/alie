"""Explicit offline copy-forward migrations; never mutate the live source.

Legacy v0 databases remain supported. Version 1 adds compatible indexes. A
migration is an operator-reviewed candidate, not an activation or downgrade.
"""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
from .common import ContractError, sha256_file
from .db_scope import check_path
from .state_backup import snapshot_state, verify_state

# Compiled-in migrations only; SQL is not accepted from the caller.
STEPS = {
    'agent': ('CREATE UNIQUE INDEX agent_revision_unique ON agent_events(workflow,agent,revision)',),
    'knowledge': ('CREATE INDEX embedding_model_scope ON embeddings(model,dim,chunk)',),
}


def migrate_copy(source, destination, domain, *, offline_reviewed=False):
    if offline_reviewed is not True:raise ContractError('explicit offline migration review required')
    if domain not in STEPS:raise ContractError('unsupported migration domain')
    source,destination=Path(source).absolute(),Path(destination).absolute()
    check_path(source);check_path(destination)
    if not source.is_file() or destination.exists() or any(Path(str(destination)+s).exists() for s in ('-wal','-shm','-journal')):
        raise ContractError('existing source and new migration destination required')
    destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.TemporaryDirectory(prefix='.alie-migrate-',dir=destination.parent) as tmp:
        staged=Path(tmp)/'candidate.db'
        snapshot=snapshot_state(source,staged,domain)
        with closing(sqlite3.connect(staged.as_uri()+'?mode=rw',uri=True,timeout=.5)) as db:
            db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
            try:
                verify_state(db,domain)
                version=db.execute('PRAGMA user_version').fetchone()[0]
                if version!=0:raise ContractError('migration requires legacy schema 0; no downgrade or repeat migration')
                for statement in STEPS[domain]:db.execute(statement)
                db.execute('PRAGMA user_version=1')
                verify_state(db,domain)
                db.commit()
            except BaseException:
                db.rollback();raise
        with closing(sqlite3.connect(staged.as_uri()+'?mode=ro',uri=True)) as db:verify_state(db,domain)
        with staged.open('r+b') as f:os.fsync(f.fileno())
        output_hash=sha256_file(staged)
        check_path(destination)
        if any(Path(str(destination)+s).exists() for s in ('-wal','-shm','-journal')):raise ContractError('destination sidecar appeared')
        os.link(staged,destination)
    return {'schema':1,'domain':domain,'from_version':0,'to_version':1,'source_snapshot_sha256':snapshot['sha256'],'sha256':output_hash,'source_preserved':True,'runtime_start_authorized':False,'production_approved':False}
