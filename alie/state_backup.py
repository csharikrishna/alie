"""Offline, non-overwriting snapshots of operator-owned agent/knowledge DBs.
Uses SQLite VACUUM INTO, not a file copy of a potentially WAL-backed database.
A restore is deliberately to a NEW path; never reactivate an inference lease.
"""
import os
import sqlite3
import tempfile
import time
from contextlib import closing, nullcontext
from pathlib import Path
from .common import ContractError, sha256_file
from .db_scope import AGENT, KNOWLEDGE, check_domain, check_path
from .resource_gate import default_gate, memory_check


def verify_state(db, domain, deadline=None):
    allowed = {'agent': AGENT, 'knowledge': KNOWLEDGE}.get(domain)
    if allowed is None:
        raise ContractError('only agent and knowledge backups are supported')
    check_domain(db, allowed, allowed)
    if db.execute('PRAGMA integrity_check(1)').fetchall() != [('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone() is not None:
        raise ContractError('database integrity check failed')
    if domain == 'knowledge':
        from .knowledge_store import KnowledgeStore, scope
        from .knowledge_integrity import verify_index_connection
        rows = db.execute('SELECT workspace,schema FROM knowledge_identity').fetchall()
        if len(rows) != 1 or rows[0][1] != 1:
            raise ContractError('unsupported knowledge schema')
        store = KnowledgeStore.__new__(KnowledgeStore)
        store.workspace = scope(rows[0][0])
        old_factory = db.row_factory
        try:
            db.row_factory = sqlite3.Row
            verify_index_connection(store, db, deadline)
        finally:
            db.row_factory = old_factory
    else:
        # Check checkpoint and archive digests via the existing store's read path.
        from .agent_store import AgentStore
        store = AgentStore.__new__(AgentStore)
        for table in ('agent_events', 'agent_archive'):
            if db.execute(f'SELECT 1 FROM {table} h LEFT JOIN agent_states s ON s.workflow=h.workflow AND s.agent=h.agent WHERE s.workflow IS NULL LIMIT 1').fetchone():
                raise ContractError('orphaned agent history')
        for w, a in db.execute('SELECT workflow,agent FROM agent_states'):
            if deadline is not None and time.monotonic()>=deadline:raise ContractError('backup verification deadline')
            store._load(db,w,a)
            for _ in store._archives(db,w,a):
                pass


def snapshot_state(source, destination, domain):
    source, destination = Path(source).absolute(), Path(destination).absolute()
    check_path(source); check_path(destination)
    if not source.is_file() or destination.exists() or source == destination:
        raise ContractError('existing source and new destination required')
    if any(Path(str(destination)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
        raise ContractError('destination sidecar exists')
    if sum(p.stat().st_size for p in (source,Path(str(source)+'-wal'),Path(str(source)+'-journal')) if p.exists()) > 1024**3:
        raise ContractError('state exceeds backup size limit')
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    gate = default_gate()
    with (gate if gate else nullcontext()):
        if gate: memory_check(start=True)
        # Private directory; SQLite requires a nonexistent/empty destination.
        with tempfile.TemporaryDirectory(prefix='.alie-backup-',dir=destination.parent) as tmp:
            staged = Path(tmp)/'snapshot.db'
            deadline = time.monotonic()+90
            def progress():
                if time.monotonic() >= deadline: return 1
                return 0
            with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True,timeout=.5)) as db:
                db.set_progress_handler(progress,1000)
                verify_state(db,domain,deadline)
                db.execute('VACUUM INTO ?', (str(staged),))
            with closing(sqlite3.connect(staged.as_uri()+'?mode=ro',uri=True,timeout=.5)) as db:
                db.set_progress_handler(progress,1000)
                verify_state(db,domain,deadline)
            os.chmod(staged,0o600)
            with staged.open('r+b') as f: os.fsync(f.fileno())
            check_path(destination)
            # Atomic no-overwrite publication. Fails safely on unsupported filesystems.
            os.link(staged,destination)
    return {'schema':1,'domain':domain,'bytes':destination.stat().st_size,'sha256':sha256_file(destination),'status':'verified_snapshot','notice':'Restore to a new path only; reconcile uncertain operations. No inference ledger restored.'}
