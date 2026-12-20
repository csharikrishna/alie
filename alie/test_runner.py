"""Run installation regressions in bounded subprocesses, with failure diagnostics."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from pathlib import Path
import argparse
import os
import subprocess
import sys
import threading

def groups(root):
    paths=sorted((Path(root)/'tests').rglob('test_*.py'))
    if not paths:raise ValueError('test inventory missing')
    # Each module has an isolated interpreter, network fixtures and executor.
    return [[p.relative_to(root).as_posix()] for p in paths]


def _default_jobs():
    raw=os.environ.get('ALIE_TEST_JOBS')
    if raw:
        try:return max(1,min(8,int(raw)))
        except ValueError:pass
    return min(4,max(1,(os.cpu_count() or 2)//2))


@contextmanager
def _module_env(env, *, windows):
    """Isolate each Windows test-module process and descendants, not production locks."""
    if windows:
        with TemporaryDirectory(prefix="alie-test-localappdata-") as directory:
            yield {**env, "LOCALAPPDATA": directory}
    else:
        yield dict(env)


def _run_group(root, index, files, timeout, env, capture=False):
    try:
        kw={'cwd':root,'timeout':timeout,'check':False,'env':env}
        if capture:
            kw['stdout']=subprocess.PIPE
            kw['stderr']=subprocess.STDOUT
            kw['text']=True
        with _module_env(env, windows=sys.platform == 'win32') as group_env:
            kw['env'] = group_env
            result=subprocess.run([sys.executable,'-m','pytest','-q','-p','no:cacheprovider','-o','faulthandler_timeout=60',*files],**kw)
        return index, files, result.returncode, (result.stdout if capture else '')
    except subprocess.TimeoutExpired as exc:
        out=(exc.stdout.decode('utf-8','replace') if isinstance(exc.stdout,bytes) else (exc.stdout or '')) if capture else ''
        return index, files, 124, out


def run(root, timeout=300, jobs=1):
    env=dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")
    # Ignore inherited test options; test outcome must reflect this release.
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    work=[(index,files) for index,files in enumerate(groups(root),1) if files]
    workers=max(1,int(jobs))
    if workers==1 or len(work)<=1:
        for index, files in work:
            print(f'ALIE regression module {index}: {files[0]}',flush=True)
            _, _, code, _ = _run_group(root, index, files, timeout, env, capture=False)
            if code==124:
                print(f'Regression group {index} timed out; installation blocked.',file=sys.stderr);return 124
            if code:return code
        return 0
    lock=threading.Lock()
    stop=threading.Event()
    def _task(item):
        index, files = item
        if stop.is_set():
            return index, files, 0, ''
        return _run_group(root, index, files, timeout, env, capture=True)
    with ThreadPoolExecutor(max_workers=min(workers,len(work))) as pool:
        futures=[pool.submit(_task,item) for item in work]
        for fut in as_completed(futures):
            index, files, code, out = fut.result()
            if stop.is_set() and code==0:
                continue
            with lock:
                print(f'ALIE regression module {index}: {files[0]}',flush=True)
                if out:
                    print(out,end='' if out.endswith('\n') else '\n',flush=True)
                if code==124:
                    stop.set()
                    print(f'Regression group {index} timed out; installation blocked.',file=sys.stderr)
                    return 124
                if code:
                    stop.set()
                    return code
    return 0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--jobs','-j',type=int,default=_default_jobs(),help='Bounded parallel module subprocesses (default: 1-4)')
    p.add_argument('--timeout',type=int,default=300,help='Per-module timeout in seconds')
    args=p.parse_args(argv)
    return run(Path.cwd(),timeout=args.timeout,jobs=args.jobs)


if __name__=='__main__':
    raise SystemExit(main())
