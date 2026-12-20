"""Separate SQLite ownership domains. Local operator-owned state, not a sandbox."""
from pathlib import Path
import stat
from .common import ContractError, reject_link

AGENT = frozenset(('agent_states', 'agent_archive', 'agent_events'))
LEDGER = frozenset(('control', 'requests', 'request_bindings', 'request_affinity', 'request_operations', 'events'))
KNOWLEDGE = frozenset(('knowledge_identity', 'sources', 'chunks', 'lexical', 'lexical_data', 'lexical_idx', 'lexical_content', 'lexical_docsize', 'lexical_config', 'symbols', 'outbound_calls', 'embeddings'))


class StorageDomainError(ContractError):
    """Unsafe or inconsistent storage; services must fail closed."""


def check_path(path):
    path = Path(path).absolute()
    for item in (path, *path.parents, *(Path(str(path) + suffix) for suffix in ('-wal', '-shm', '-journal'))):
        try:reject_link(item)
        except ContractError as e:raise StorageDomainError(str(e)) from e
    for item in (path, *(Path(str(path) + suffix) for suffix in ('-wal', '-shm', '-journal'))):
        try:
            info=item.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
                raise StorageDomainError('database requires unaliased regular files')
        except FileNotFoundError:
            pass


def check_domain(db, allowed, required=(), *, allow_empty=False):
    # Legacy schema 0 remains readable. Version 1 is an explicit compatible
    # migration for agent/knowledge snapshots; never open a future schema.
    version=db.execute('PRAGMA user_version').fetchone()[0]
    supported=(0,1) if allowed in (AGENT,KNOWLEDGE) else (0,)
    if version not in supported:raise StorageDomainError('unsupported database schema version')
    objects = db.execute("SELECT name,type FROM sqlite_master WHERE type IN ('table','view','trigger') AND name NOT GLOB 'sqlite_*'").fetchall()
    names = {r[0] for r in objects}
    if any(r[1] != 'table' for r in objects) or names - allowed:
        raise StorageDomainError('database belongs to a different storage domain or contains unexpected objects')
    if not names and allow_empty:
        return
    if not set(required) <= names:
        raise StorageDomainError('incomplete database storage domain')
    if version==1:
        index,table,unique,columns=(('agent_revision_unique','agent_events',1,('workflow','agent','revision')) if allowed==AGENT else ('embedding_model_scope','embeddings',0,('model','dim','chunk')))
        rows=db.execute(f'PRAGMA index_list({table})').fetchall()
        found=[r for r in rows if r[1]==index]
        if len(found)!=1 or found[0][2]!=unique or found[0][4]!=0 or tuple(r[2] for r in db.execute(f'PRAGMA index_info({index})'))!=columns:
            raise StorageDomainError('schema version 1 migration index missing or invalid')
