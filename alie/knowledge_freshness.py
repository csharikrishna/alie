"""Optional live working-tree binding; citations themselves remain immutable history."""
from pathlib import Path
from .common import ContractError, portable_parts, reject_link
from .knowledge_store import MAX_TEXT, scope
import hashlib
import stat

_REPARSE_ATTR = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)


def verify_results(rows, root, alias):
    prefix='repo/'+scope(alias)+'/'
    root=Path(root).absolute()
    for p in (root,*root.parents):reject_link(p)
    root_resolved=root.resolve();verified_dirs={root}
    observed={}
    signature=lambda st:(st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_ino,st.st_mode,st.st_nlink)
    def resolve_repo(name):
        parts=portable_parts(name)
        cur=root
        for part in parts[:-1]:
            cur=cur/part
            if cur not in verified_dirs:
                reject_link(cur)
                verified_dirs.add(cur)
        target=cur/parts[-1]
        reject_link(target)
        resolved=target.resolve()
        if not resolved.is_relative_to(root_resolved):
            raise ContractError('artifact escapes root')
        if not resolved.is_file() or resolved.stat().st_nlink!=1:
            raise ContractError('unaliased regular source file required')
        return resolved
    try:
        for row in rows:
            if not row.get('active') or not row['locator'].startswith(prefix):
                continue
            locator=row['locator']
            if locator not in observed:
                path=resolve_repo(locator[len(prefix):])
                before=signature(path.stat())
                with path.open('rb') as stream:raw=stream.read(MAX_TEXT+1)
                after=signature(path.stat())
                if before!=after or len(raw)>MAX_TEXT:
                    raise ContractError('working tree differs from indexed evidence')
                observed[locator]=(path,after,hashlib.sha256(raw).hexdigest())
            if observed[locator][2]!=row['raw_hash']:
                raise ContractError('working tree differs from indexed evidence')
        # Cache lasts only for this verification. Detect changes between reads
        # and publication; every returned citation must agree with its source.
        for locator,(path,stamp,_) in observed.items():
            st=path.lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&_REPARSE_ATTR or signature(st)!=stamp:
                raise ContractError('working tree changed during retrieval')
    except (OSError,ContractError) as exc:
        raise ContractError('live repository evidence stale or unavailable; synchronize before retrieval') from exc
    for row in rows:
        if row.get('active') and row['locator'] in observed:
            row['freshness']='working_tree_hash_verified_at_read'
