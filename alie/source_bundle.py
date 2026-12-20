"""Offline import of reviewed source snapshots. Never executes upstream code.
Archive hashes identify supplied bytes, NOT an independently verified Git commit.
"""
from __future__ import annotations
import hashlib, os, shutil, stat, tempfile, zipfile
from pathlib import Path, PurePosixPath
from .common import ContractError, canonical, digest, require_sha, safe_relative, sha256_file, strict_json, reject_link, portable_parts

MAX_ARCHIVE=2*1024**3
MAX_FILE=256*1024**2
MAX_TOTAL=4*1024**3
MAX_ENTRIES=150000


def portable_name(raw):
    name=raw.removeprefix('./').rstrip('/')
    if not name:
        if raw not in ('./',''):raise ContractError('invalid archive root')
        return ''
    parts=name.split('/')
    if any(x.casefold()=='.git' for x in parts):raise ContractError('Git metadata forbidden in source snapshot')
    # Validate lexically before any write; safe_relative also rejects Windows aliases.
    portable_parts(name)
    return name


def tree_inventory(root):
    root=Path(root).absolute()
    for part in (root,*root.parents):reject_link(part)
    if not root.is_dir():raise ContractError('invalid source tree')
    rows=[];seen=set();total=0
    for p in root.rglob('*'):
        n=p.relative_to(root).as_posix();portable_name(n)
        if n.casefold() in seen:raise ContractError('case-insensitive source path collision')
        seen.add(n.casefold())
        reject_link(p)
        if p.is_dir():continue
        if not p.is_file():raise ContractError('non-regular source entry')
        size=p.stat().st_size;total+=size
        if size>MAX_FILE or total>MAX_TOTAL or len(rows)>=MAX_ENTRIES:raise ContractError('source inventory limit')
        rows.append([n,size,sha256_file(p)])
    rows.sort(key=lambda r:r[0])
    return {'files':len(rows),'bytes':total,'tree_sha256':digest(rows)}


def source_gaps(root, name):
    """Known missing build inputs, NOT an exhaustive dependency/build audit."""
    root=Path(root);missing=[]
    if name.startswith('llama.cpp') or name in ('tandem.cpp','Betelgeuse'):
        for rel in ('src/models','tools/mtmd/models/models.h'):
            if not (root/rel).exists():missing.append(rel)
        # The standalone ggml build may need this template (observed on baseline).
        if (root/'ggml/CMakeLists.txt').is_file() and not (root/'ggml/ggml.pc.in').is_file():
            if 'ggml.pc.in' in (root/'ggml/CMakeLists.txt').read_text(errors='replace'):missing.append('ggml/ggml.pc.in (standalone ggml build)')
    if name.startswith('llama-swap'):
        for rel in ('LICENSE.md','go.mod','go.sum','internal/process/process_command.go','docs/config.example.yaml'):
            if not (root/rel).is_file():missing.append(rel)
    return missing


def verify_snapshot(root, record):
    observed=tree_inventory(root)
    if observed!={k:record[k] for k in ('files','bytes','tree_sha256')}:raise ContractError('source tree differs from reviewed upload')
    return dict(observed,name=record['name'],reported_commit=record['commit'],known_missing=source_gaps(root,record['name']),commit_independently_verified=False,build_verified=False)


def import_bundle(archive, destination, catalog, selected):
    """Extract only selected trees from the exact archived upload; no git/build fallback."""
    archive=Path(archive).absolute();destination=Path(destination).absolute()
    for path in (archive,destination):
        for part in (path,*path.parents):reject_link(part)
    if destination.exists() or destination.is_symlink():raise ContractError('source destination must be new')
    if not archive.is_file() or archive.stat().st_size>MAX_ARCHIVE or sha256_file(archive)!=require_sha(catalog['archive_sha256']):raise ContractError('archive does not match reviewed upload')
    if catalog.get('schema')!=1:raise ContractError('unsupported source catalog')
    records=catalog['snapshots'];names=set(selected)
    if not names or len(names)!=len(selected) or not names<=set(records):raise ContractError('invalid source selection')
    destination.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix='.alie-source-',dir=destination.parent))
    try:
        with zipfile.ZipFile(archive) as z:
            entries=z.infolist()
            if len(entries)>MAX_ENTRIES:raise ContractError('archive entry limit')
            seen=set();total=0;manifest=None
            for info in entries:
                name=portable_name(info.filename)
                if not name:continue
                mode=(info.external_attr>>16)&0xffff
                if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR)):raise ContractError('non-regular archive entry')
                folded=name.casefold()
                if folded in seen:raise ContractError('duplicate archive path')
                seen.add(folded)
                top,sep,relative=name.partition('/')
                if top=='SOURCE_MANIFEST.json' and not sep and not info.is_dir():
                    if info.file_size>1024**2:raise ContractError('source manifest too large')
                    manifest=strict_json(z.read(info).decode('utf-8-sig'))
                    continue
                if top not in records:raise ContractError('unexpected snapshot name')
                if info.is_dir():continue
                if not sep or info.file_size>MAX_FILE:raise ContractError('invalid source archive entry')
                total+=info.file_size
                if total>MAX_TOTAL:raise ContractError('archive extraction limit')
                if top not in names:continue
                target=safe_relative(tmp,name);target.parent.mkdir(parents=True,exist_ok=True)
                with z.open(info) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst,1024**2)
                if target.stat().st_size!=info.file_size:raise ContractError('source entry size mismatch')
            if not isinstance(manifest,list) or digest(manifest)!=catalog['manifest_sha256']:raise ContractError('source manifest mismatch')
        result=[verify_snapshot(tmp/name,records[name]) for name in sorted(names)]
        # New directory only. Do not allow source import to replace any checkout.
        if destination.exists():raise ContractError('source destination appeared during import')
        os.rename(tmp,destination)
        return {'schema':1,'archive_sha256':catalog['archive_sha256'],'snapshots':result,'build_verified':False,'production_approved':False}
    finally:
        if tmp.exists():shutil.rmtree(tmp)


def restore_bundle(archive, supplement, destination, catalog, restored, selected):
    """Reconstruct reviewed snapshots from two locked uploads, without overwrites.

    The new directory is published only after exact final tree verification.
    Source provenance remains archive-based, not a verified Git checkout.
    """
    archive, supplement, destination = (Path(p).absolute() for p in (archive,supplement,destination))
    for path in (archive,supplement,destination):
        for part in (path,*path.parents):reject_link(part)
    if destination.exists() or destination.is_symlink():
        raise ContractError('restore destination must be new')
    names=set(selected)
    if (restored.get('schema')!=1 or restored['base_archive_sha256']!=catalog['archive_sha256']
        or restored['manifest_sha256']!=catalog['manifest_sha256'] or not names
        or len(names)!=len(selected) or not names<=set(restored['snapshots'])):
        raise ContractError('invalid restored catalog or selection')
    if not supplement.is_file() or supplement.stat().st_size>MAX_ARCHIVE or sha256_file(supplement)!=require_sha(restored['supplement_sha256']):
        raise ContractError('supplement does not match reviewed upload')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.alie-restore-',dir=destination.parent) as stage:
        tmp=Path(stage)/'sources'
        import_bundle(archive,tmp,catalog,selected)
        added={n:0 for n in names};seen=set();total=0;manifest=None
        with zipfile.ZipFile(supplement) as z:
            if len(z.infolist())>MAX_ENTRIES:raise ContractError('supplement entry limit')
            for info in z.infolist():
                name=portable_name(info.filename)
                if not name:continue
                mode=(info.external_attr>>16)&0xffff
                if stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR):raise ContractError('non-regular supplement entry')
                if name.casefold() in seen:raise ContractError('duplicate supplement path')
                seen.add(name.casefold())
                top,sep,rel=name.partition('/')
                if name=='SOURCE_MANIFEST.json' and not info.is_dir():
                    if info.file_size>1024**2:raise ContractError('source manifest too large')
                    manifest=strict_json(z.read(info).decode('utf-8-sig'));continue
                if top not in restored['snapshots']:raise ContractError('unexpected supplement snapshot')
                if info.is_dir():continue
                total+=info.file_size
                if not sep or info.file_size>MAX_FILE or total>MAX_TOTAL:raise ContractError('supplement extraction limit')
                if top not in names:continue
                target=safe_relative(tmp,name)
                if target.exists():raise ContractError('supplement may not overwrite a source file')
                target.parent.mkdir(parents=True,exist_ok=True)
                with z.open(info) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst,1024**2)
                if target.stat().st_size!=info.file_size:raise ContractError('supplement size mismatch')
                added[top]+=1
        if not isinstance(manifest,list) or digest(manifest)!=catalog['manifest_sha256']:raise ContractError('supplement manifest mismatch')
        results=[]
        for n in sorted(names):
            record=restored['snapshots'][n]
            if record['commit']!=catalog['snapshots'][n]['commit'] or added[n]!=restored['added'][n]:raise ContractError('supplement snapshot identity mismatch')
            results.append(verify_snapshot(tmp/n,dict(record,name=n)))
        if destination.exists():raise ContractError('restore destination appeared during import')
        os.rename(tmp,destination)
        return {'schema':1,'base_archive_sha256':catalog['archive_sha256'],'supplement_sha256':restored['supplement_sha256'],'added':added,'snapshots':results,'build_verified':False,'production_approved':False}
