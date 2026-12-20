"""Verified, offline release staging and rollback. No runtime activation or execution.
The caller must obtain the expected manifest digest through a trusted channel.
SQLite serializes release selection; a release pointer is not an inference lease.
"""
import os, shutil, sqlite3, tempfile
from pathlib import Path
from contextlib import closing
from .common import ContractError, canonical, digest, read_json, require_sha, safe_relative, sha256_file, atomic_write, reject_link
from .profiles import exact, integer
from .db_scope import check_path, check_domain

RELEASE_DOMAIN=frozenset({'selection'})

ROOT_FILES={'AGENTS.md','README.md','pyproject.toml','.gitignore','upstream-core.zip','knowledge-vec-source.zip','Install-ALIE.ps1','Start-ALIE.ps1','.github/workflows/ci.yml'}
DIR_SUFFIX={'alie':{'.py'},'tests':{'.py'},'config':{'.json','.txt'},'scripts':{'.ps1'},'docs':{'.md'},'audit':{'.md','.txt','.json'}}


def permitted(name):
    path=Path(name)
    return name in ROOT_FILES or (len(path.parts)>=2 and path.parts[0] in DIR_SUFFIX and path.suffix in DIR_SUFFIX[path.parts[0]] and not any(x.startswith('.') for x in path.parts))


def inventory(root):
    root=Path(root).absolute(); files=[]; seen_fold=set()
    for parent in (root,*root.parents):reject_link(parent)
    for p in root.rglob('*'):
        name=p.relative_to(root).as_posix()
        if not permitted(name):continue
        reject_link(p)
        for parent in p.parents:
            if parent!=root and parent.is_relative_to(root):reject_link(parent)
        if p.is_dir():continue
        if not p.is_file() or p.stat().st_nlink!=1:raise ContractError('unsafe or aliased release source file')
        safe_relative(root,name)
        fold=name.casefold()
        if fold in seen_fold:raise ContractError('duplicate or ambiguous release file path')
        seen_fold.add(fold)
        files.append({'path':name,'bytes':p.stat().st_size,'sha256':sha256_file(p)})
    files.sort(key=lambda item:item['path'])
    if not {'pyproject.toml','README.md','alie/cli.py'}<= {f['path'] for f in files}:raise ContractError('incomplete release source')
    names={f['path'] for f in files}
    if ('config/core-pack.json' in names)!=('upstream-core.zip' in names):raise ContractError('incomplete bundled upstream source')
    if ('config/knowledge-vec-source.json' in names)!=('knowledge-vec-source.zip' in names):raise ContractError('incomplete bundled knowledge source')
    return {'schema':1,'files':files}


def verify(root,manifest,expected):
    require_sha(expected); exact(manifest,('schema','files'))
    if type(manifest['schema']) is not int or manifest['schema']!=1 or digest(manifest)!=expected:raise ContractError('release manifest digest mismatch')
    if not isinstance(manifest['files'],list) or not 3<=len(manifest['files'])<=1000:raise ContractError('invalid release inventory')
    seen=set()
    for f in manifest['files']:
        exact(f,('path','bytes','sha256'));require_sha(f['sha256']);integer(f['bytes'],0,64*1024**2)
        p=safe_relative(root,f['path'])
        if not permitted(f['path']) or f['path'].casefold() in seen:raise ContractError('invalid release file path')
        seen.add(f['path'].casefold())
        if not p.is_file() or p.stat().st_nlink!=1 or p.stat().st_size!=f['bytes'] or sha256_file(p)!=f['sha256']:raise ContractError('release artifact mismatch')
    inv=inventory(root)
    # Compare sorted by canonical POSIX path so existing Windows-ordered manifests remain verifiable.
    if len(manifest['files'])!=len(inv['files']) or sorted(manifest['files'],key=lambda item:item['path'])!=inv['files']:
        raise ContractError('unexpected or missing release source files')
    return expected


def verify_clean(root,manifest,expected):
    """Verify a distributable tree, including files outside the source whitelist.

    Developer checkout inventory is intentionally filtered. Do not confuse it
    with a clean signed release: unlisted bytecode, DLLs or startup scripts may
    be importable/executable even though they are not source inventory entries.
    """
    rid=verify(root,manifest,expected)
    root=Path(root).absolute()
    expected_files={f['path'] for f in manifest['files']}
    actual=set()
    for entry in root.rglob('*'):
        reject_link(entry)
        if entry.is_dir():continue
        if not entry.is_file() or entry.stat().st_nlink!=1:raise ContractError('unexpected release special or aliased file')
        name=entry.relative_to(root).as_posix()
        if name=='release.manifest.json':
            if entry.stat().st_size>1024**2 or read_json(entry)!=manifest:raise ContractError('embedded release manifest mismatch')
        else:actual.add(name)
    if actual!=expected_files:raise ContractError('unexpected file in clean release')
    return rid


class ReleaseStore:
    def __init__(self,root,*,create=True):
        self.root=Path(root).absolute()
        for p in (self.root,*self.root.parents):reject_link(p)
        self.releases=self.root/'releases';reject_link(self.releases)
        self.db=self.root/'release-state.sqlite'
        check_path(self.db)
        new=not self.db.exists()
        if new and (not create or (self.releases.exists() and any(self.releases.iterdir()))):
            raise ContractError('missing release selection state')
        if not new:
            if not self.releases.is_dir():raise ContractError('missing release directory')
            if not create:
                self.status()
                return
        else:
            self.root.mkdir(parents=True,exist_ok=True)
            self.releases.mkdir(exist_ok=True)
            try:
                fd=os.open(self.db,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
            except FileExistsError:new=False
        with closing(self.connect(initializing=True)) as db:
            db.execute('BEGIN IMMEDIATE')
            check_domain(db,RELEASE_DOMAIN,RELEASE_DOMAIN,allow_empty=new)
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='selection'").fetchone():
                db.execute('CREATE TABLE selection(id INTEGER PRIMARY KEY CHECK(id=1), current TEXT, previous TEXT)')
                db.execute('INSERT INTO selection VALUES(1,NULL,NULL)')
            if db.execute('SELECT id FROM selection').fetchall()!=[(1,)]:raise ContractError('invalid release selection state')
            db.commit()
    def connect(self,initializing=False,read_only=False):
        check_path(self.db)
        reject_link(self.releases)
        if not self.db.is_file():raise ContractError('missing release selection state')
        db=sqlite3.connect(self.db.as_uri()+ ('?mode=ro' if read_only else '?mode=rw'),uri=True,timeout=5)
        try:
            if read_only:db.execute('PRAGMA query_only=ON')
            else:db.execute('PRAGMA synchronous=FULL')
            if not initializing:check_domain(db,RELEASE_DOMAIN,RELEASE_DOMAIN)
            return db
        except BaseException:
            db.close();raise
    def stage(self,source,manifest,expected):
        self.status()
        source=Path(source).absolute();verify(source,manifest,expected)
        target=self.releases/expected
        if target.exists():self.verify_staged(expected);return expected
        tmp=Path(tempfile.mkdtemp(prefix='.staging-',dir=self.releases))
        try:
            for f in manifest['files']:
                dst=safe_relative(tmp,f['path']);dst.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(safe_relative(source,f['path']),dst)
            verify(tmp,manifest,expected)
            atomic_write(tmp/'release.manifest.json',canonical(manifest))
            try:os.rename(tmp,target)
            except OSError:
                if not target.exists():raise
                self.verify_staged(expected)
            return expected
        finally:
            if tmp.exists():shutil.rmtree(tmp)
    def verify_staged(self,rid):
        check_path(self.db);reject_link(self.releases)
        require_sha(rid);p=self.releases/rid
        reject_link(p)
        mp=p/'release.manifest.json'
        reject_link(mp)
        if not mp.is_file() or mp.stat().st_nlink!=1:raise ContractError('invalid staged manifest')
        if mp.stat().st_size>1024**2:raise ContractError('oversized staged manifest')
        manifest=read_json(mp);verify_clean(p,manifest,rid)
        return rid
    def status(self):
        with closing(self.connect(read_only=True)) as db:
            row=db.execute('SELECT current,previous FROM selection WHERE id=1').fetchone()
            if row is None:raise ContractError('missing release selection state')
            current,previous=row
            for value in row:
                if value is not None:require_sha(value)
        return {'current':current,'previous':previous,'runtime_start_authorized':False,'production_approved':False}
    def select(self,rid,expected_current):
        self.verify_staged(rid)
        if expected_current is not None:require_sha(expected_current)
        with closing(self.connect()) as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT current,previous FROM selection WHERE id=1').fetchone()
            if row is None:raise ContractError('missing release selection state')
            current,previous=row
            for value in row:
                if value is not None:require_sha(value)
            if current!=expected_current:raise ContractError('stale release selection')
            if current!=rid:
                db.execute('UPDATE selection SET current=?,previous=? WHERE id=1',(rid,current))
            db.commit()
        return self.status()
    def rollback(self,expected_current):
        require_sha(expected_current)
        s=self.status()
        if s['current']!=expected_current or s['previous'] is None:raise ContractError('no matching rollback target')
        return self.select(s['previous'],expected_current)
