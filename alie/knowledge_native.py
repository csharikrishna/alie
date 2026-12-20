"""Offline Linux build of reviewed sqlite-vec C snapshot. Windows extension needs separate qualification."""
import argparse,json,shutil,sqlite3,string,subprocess,sys,tempfile,zipfile
from pathlib import Path
from .common import ContractError,sha256_file,require_sha,safe_relative,reject_link,atomic_write,read_json
from .profiles import exact


def build(repo,out):
    if not sys.platform.startswith('linux'):raise ContractError('Linux-only recipe; use reviewed Windows extension')
    repo=Path(repo).resolve();out=Path(out).absolute()
    if out.exists() or out.name!='vec0.so':raise ContractError('output must be a new vec0.so path')
    for p in [out,*out.parents]:reject_link(p)
    archive=repo/'knowledge-vec-source.zip';lock=read_json(repo/'config/knowledge-vec-source.json')
    exact(lock,('schema','archive_sha256','commit','version','files'));require_sha(lock['archive_sha256']);require_sha(lock['commit'],40)
    if lock['schema']!=1 or lock['commit']!='04d28bd21773981e2d266bbf6aa4efbd011eb4f6' or lock['version']!='0.1.10-alpha.4' or sha256_file(archive)!=lock['archive_sha256']:raise ContractError('native source identity mismatch')
    with tempfile.TemporaryDirectory(prefix='alie-vec-') as d:
        root=Path(d)
        with zipfile.ZipFile(archive) as z:
            if len(z.namelist())!=len(lock['files']) or set(z.namelist())!=set(lock['files']):raise ContractError('native source inventory mismatch')
            for name,meta in lock['files'].items():
                exact(meta,('sha256','bytes'));require_sha(meta['sha256']);p=safe_relative(root,name)
                if z.getinfo(name).file_size!=meta['bytes'] or not 0<meta['bytes']<=1024**2:raise ContractError('native source size mismatch')
                p.write_bytes(z.read(name))
                if sha256_file(p)!=meta['sha256']:raise ContractError('native source hash mismatch')
        header=string.Template((root/'sqlite-vec.h.tmpl').read_text()).substitute(VERSION=lock['version'],DATE='2026-12-13',SOURCE=lock['commit'],VERSION_MAJOR=0,VERSION_MINOR=1,VERSION_PATCH=10)
        (root/'sqlite-vec.h').write_text(header)
        compiler=shutil.which('cc')
        if not compiler:raise ContractError('C compiler required')
        proc=subprocess.run([compiler,'-O2','-shared','-fPIC','-DSQLITE_VEC_ENABLE_DISKANN=0','sqlite-vec.c','-o','vec0.so','-lm'],cwd=root,timeout=120,check=False,capture_output=True)
        if proc.returncode:raise ContractError('native sqlite-vec compile failed: '+proc.stderr.decode(errors='replace')[-1500:])
        lib=root/'vec0.so';db=sqlite3.connect(':memory:')
        try:
            db.enable_load_extension(True)
            try:db.load_extension(str(lib))
            finally:db.enable_load_extension(False)
            version,distance=db.execute("SELECT vec_version(),vec_distance_cosine('[1,0]','[1,0]')").fetchone()
            if version!='v'+lock['version'] or distance!=0:raise ContractError('native extension probe failed')
        finally:db.close()
        atomic_write(out,lib.read_bytes())
        return {'commit':lock['commit'],'version':version,'sha256':sha256_file(out),'output':str(out),'sqlite_version':sqlite3.sqlite_version,'distance_self':distance,'production_approved':False}


def main():
    p=argparse.ArgumentParser();p.add_argument('--repo',type=Path,default=Path.cwd());p.add_argument('--out',type=Path,required=True);p.add_argument('--reviewed-source',action='store_true',required=True);a=p.parse_args()
    try:print(json.dumps(build(a.repo,a.out),indent=2));return 0
    except (ValueError,OSError,sqlite3.Error,subprocess.SubprocessError) as e:print(str(e),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
