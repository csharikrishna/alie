"""Operator-approved Git tracked working-tree synchronization. No hooks or Git network operations."""
import hashlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
from contextlib import nullcontext
from pathlib import Path
from .common import ContractError, portable_parts, reject_link, safe_relative
from .knowledge_store import MAX_TEXT, scope, chunks
from .resource_gate import default_gate, memory_check

_GIT_CACHE = {'path': None, 'exec': None}
_EXCLUDED_RE = re.compile(r'(?i)(secret|credential|password|private.key|token)')
_REPARSE_ATTR = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)

CODE={'.py','.js','.ts','.tsx','.jsx','.go','.rs','.cpp','.c','.h','.hpp','.java','.cs','.sql','.sh','.ps1','.psm1','.bash','.zsh','.kt','.kts','.rb','.php','.swift','.scala','.lua'}
TEXT={'.txt','.md','.rst','.json','.yaml','.yml','.toml','.ini','.cfg','.xml','.html','.htm','.css'}

def classify_path(name):
    suffix=Path(name).suffix.lower()
    if suffix not in CODE|TEXT:raise ContractError('unsupported local text format')
    return ('code' if suffix in CODE else 'document','utf8-python-ast-v1' if suffix=='.py' else 'utf8-lines-v1')
EXCLUDED={'node_modules','vendor','dist','build','target','coverage','venv','__pycache__'}
# Defense in depth, NOT a comprehensive secret scanner. Review content before indexing.
SECRET=re.compile(rb'-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bgh[pousr]_[A-Za-z0-9]{30,}\b|\bsk-[A-Za-z0-9_-]{24,}\b')


def reject_credentials(data):
    if isinstance(data,str):data=data.encode('utf-8')
    if SECRET.search(data):raise ContractError('possible credential in source or outbound data; review before proceeding')


CONFIG_TEXT={'.json','.yaml','.yml','.toml','.ini','.cfg'}
# Conservative direct-assignment check, not a comprehensive secret scanner.
# Sensitive config fields (including placeholders) require manual exclusion.
CONFIG_SECRET=re.compile(r'''(?im)(?:^|[,{])[^\S\r\n]*["']?(?:password|passwd|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|secret[_-]?key|private[_-]?key|token|secret)["']?[^\S\r\n]*[:=][^\S\r\n]*(?:"[^"\r\n]+"|'[^'\r\n]+'|[^\s"'{}\[\],#;][^\r\n,}#;]*)''')


def reject_configuration_credentials(name,body):
    if Path(name).suffix.lower() in CONFIG_TEXT and CONFIG_SECRET.search(body):
        raise ContractError('possible credential assignment in configuration; exclude sensitive configuration before indexing')


def excluded(name):
    return any(x.startswith('.') or x.lower() in EXCLUDED or _EXCLUDED_RE.search(x) for x in name.split('/'))


def approved_path(root,name):
    root=Path(root).absolute()
    for p in (root,*root.parents):reject_link(p)
    if not isinstance(name,str) or excluded(name):raise ContractError('excluded sensitive path')
    p=safe_relative(root,name)
    if not p.is_file() or p.stat().st_nlink!=1:raise ContractError('unaliased regular source file required')
    return p


def _git_executable():
    env_path = os.environ.get('PATH')
    if _GIT_CACHE['exec'] and _GIT_CACHE['path'] == env_path:
        return _GIT_CACHE['exec']
    executable = shutil.which('git')
    if not executable:raise ContractError('Git executable required')
    _GIT_CACHE['path'] = env_path
    _GIT_CACHE['exec'] = executable
    return executable


def git(root,*args):
    executable=_git_executable()
    env={k:v for k,v in os.environ.items() if k.upper() in {'PATH','SYSTEMROOT','WINDIR','TEMP','TMP','TMPDIR','HOME','USERPROFILE','LOCALAPPDATA','LANG','LC_ALL','SYSTEMDRIVE'}}
    env.update({'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull,'GIT_OPTIONAL_LOCKS':'0','GIT_TERMINAL_PROMPT':'0'})
    # No config-supplied fsmonitor executable; only local inventory commands are allowed.
    with tempfile.TemporaryFile() as output:
        try:p=subprocess.run([executable,'-c','core.fsmonitor=false','-c','core.hooksPath='+os.devnull,'-C',str(root),*args],env=env,stdout=output,stderr=subprocess.DEVNULL,timeout=20)
        except subprocess.TimeoutExpired as e:raise ContractError('Git inventory deadline exceeded') from e
        output.seek(0);data=output.read(4*1024**2+1)
    if p.returncode or len(data)>4*1024**2:raise ContractError('Git inventory failed or too large')
    return data


def inventory(root,*,verify_toplevel=True):
    if verify_toplevel and Path(os.fsdecode(git(root,'rev-parse','--show-toplevel').strip())).resolve()!=root.resolve():raise ContractError('operator root must be Git top level')
    raw=git(root,'ls-files','--stage','-z');names={}
    for entry in raw.split(b'\0'):
        if not entry:continue
        meta,sep,name=entry.partition(b'\t')
        if not sep:raise ContractError('invalid Git inventory')
        mode,oid,stage=meta.split()
        if stage!=b'0':raise ContractError('unmerged Git index; resolve first')
        try:path=name.decode('utf-8')
        except UnicodeError as e:raise ContractError('non-UTF8 Git path') from e
        if path.casefold() in names:raise ContractError('ambiguous case-insensitive Git path')
        names[path.casefold()]=(path,mode)
    return raw,list(names.values())


def sync_repository(store,root,alias):
    """Commit all changed active versions and removals together, or leave index unchanged."""
    alias=scope(alias);root=Path(root).absolute();prefix=f'repo/{alias}/'
    for p in (root,*root.parents):reject_link(p)
    gate=default_gate()
    with (gate if gate else nullcontext()):
        if gate:memory_check(start=True)
        before,entries=inventory(root);snapshot={};observed={};skipped=0;total=0
        root_resolved=root.resolve();verified_dirs={root}
        def signature(st):return (st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_ino,st.st_mode,st.st_nlink)
        def repo_path(name):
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
            return resolved
        def verify_observed():
            if before!=inventory(root,verify_toplevel=False)[0]:raise ContractError('Git inventory changed during scan')
            for p,expected in observed.values():
                try:
                    st=p.lstat()
                    if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&_REPARSE_ATTR:
                        raise ContractError('artifact link or reparse point forbidden')
                    current=signature(st)
                except FileNotFoundError:current=None
                if current!=expected:raise ContractError('working tree changed during scan')
        for name,mode in entries:
            if mode not in (b'100644',b'100755') or excluded(name) or Path(name).suffix.lower() not in CODE|TEXT:
                skipped+=1;continue
            p=repo_path(name)
            try:st=p.stat()
            except FileNotFoundError:
                observed[name]=(p,None);continue # deletion in tracked working tree
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:raise ContractError('nonregular or aliased tracked source')
            observed[name]=(p,signature(st))
            with p.open('rb') as f:raw=f.read(MAX_TEXT+1)
            after=p.stat()
            if signature(st)!=signature(after):raise ContractError('working tree changed during scan')
            if len(raw)>MAX_TEXT:raise ContractError('tracked source exceeds size limit; narrow repository')
            reject_credentials(raw)
            try:body=raw.decode('utf-8-sig')
            except UnicodeError as e:raise ContractError('non-UTF8 tracked source') from e
            if not body.strip():continue
            total+=len(raw)
            if len(snapshot)>=1000 or total>16*1024**2:raise ContractError('repository snapshot quota; no changes applied')
            snapshot[prefix+name]=(name,raw,body,hashlib.sha256(raw).hexdigest(),st)
        verify_observed()
        changed=[];removed=[];unchanged=0;lexical_expected={}
        with store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            # LIKE with wildcards in alias is unsafe; exact prefix comparison instead.
            old={r['locator']:r for r in db.execute('SELECT id,locator,kind,raw_sha,sha,parser,title,active FROM sources WHERE workspace=? AND active=1 AND substr(locator,1,?)=? AND kind IN (\'code\',\'document\')',(store.workspace,len(prefix),prefix))}
            for loc,(name,raw,body,h,_) in snapshot.items():
                if gate:memory_check()
                previous=old.get(loc)
                kind,parser=classify_path(name)
                if previous and previous['raw_sha']==h and previous['parser']==parser and previous['kind']==kind:
                    from .common import digest
                    # Compare stored bytes for this source only; do not retain all old bodies.
                    stored=db.execute('SELECT raw,body FROM sources WHERE id=? AND workspace=?',(previous['id'],store.workspace)).fetchone()
                    if stored is None or stored[0]!=raw or stored[1]!=body or previous['sha']!=hashlib.sha256(body.encode()).hexdigest() or previous['id']!=digest([store.workspace,kind,loc,previous['title'],previous['sha'],h,parser]):raise ContractError('existing repository source integrity mismatch')
                    del stored
                    expected=[(digest([previous['id'],a,b]),previous['id'],a,b,l,r,t) for a,b,l,r,t in chunks(body,kind=='code' and name.lower().endswith('.py'))]
                    store._verify_index_rows(db,previous,expected,lexical=False)
                    lexical_expected[previous['id']]=sorted((r[0],r[-1],previous['title']) for r in expected)
                    unchanged+=1;continue
                changed.append(store.ingest(kind,loc,Path(name).name,body,parser,raw,_transaction=db)['source_id'])
            store._verify_lexical_batch(db,lexical_expected)
            for loc,previous in old.items():
                if loc not in snapshot:
                    store.deactivate(previous['id'],_transaction=db);removed.append(previous['id'])
            # Validate again after a write transaction. Git cannot freeze an
            # externally editable working tree; edits after this observation
            # still require explicit resynchronization.
            if changed or removed:
                verify_observed()
        from .common import digest
        return {'snapshot_hash':digest(sorted((loc,row[3]) for loc,row in snapshot.items())),'repository':alias,'tracked_files':len(entries),'indexed_files':len(snapshot),'skipped':skipped,'unchanged':unchanged,'changed_source_ids':changed,'deactivated_source_ids':removed,'notice':'Tracked working-tree bytes only; rerun after edits. Historical citations remain available. No automatic indexing of untracked files.'}
