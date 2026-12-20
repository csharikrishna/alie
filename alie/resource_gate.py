"""Cooperating native-host workloads share one OS-owned lock. Not a security sandbox."""
import errno
import os
import stat
import sys
from pathlib import Path
from contextlib import contextmanager
from .common import ContractError, reject_link


class ResourceBusy(ContractError):
    pass


def default_gate():
    if sys.platform != 'win32':
        return None
    home = os.environ.get('LOCALAPPDATA')
    if not home or not Path(home).is_absolute():
        raise ContractError('native Windows LOCALAPPDATA required for resource coordination')
    return ResourceGate(Path(home) / 'ALIE' / 'resource-v1.lock')


class ResourceGate:
    def __init__(self, path):
        self.path = Path(path).absolute()
        self.fd = None

    def acquire(self):
        if self.fd is not None:
            raise ContractError('resource lock already owned')
        for p in (self.path, *self.path.parents):
            reject_link(p)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0), 0o600)
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
                raise ContractError('resource lock must be an unaliased regular file')
            if sys.platform == 'win32':
                import msvcrt
                # Windows byte-range locks may extend past EOF. Never unlink the lock file.
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.fd = fd
        except OSError as e:
            os.close(fd)
            if e.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK) or getattr(e, 'winerror', None) in (33, 36):
                raise ResourceBusy('shared inference/knowledge resource busy') from e
            raise
        except BaseException:
            os.close(fd)
            raise
        return self

    def release(self):
        if self.fd is not None:
            fd, self.fd = self.fd, None
            os.close(fd)  # OS releases lock, including on process death.

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *args):
        self.release()


def memory_check(start=False):
    import psutil
    from .hardware import windows_commit
    if psutil.virtual_memory().available < (3 if start else 2) * 1024**3:
        raise ContractError('knowledge RAM reserve unavailable')
    if sys.platform == 'win32':
        commit = windows_commit()
        if type(commit) is not int or commit < (3 if start else 2) * 1024**3:
            raise ContractError('knowledge commit reserve unavailable')


@contextmanager
def coordinated_memory():
    """Short-lived native-host admission for standalone heavy DB operations.

    The existing Windows lock is shared with inference, workers and snapshots.
    No reservation is invented on an unsupported platform. Internal operations
    in an already coordinated repository transaction must not acquire it again.
    """
    gate=default_gate()
    if gate is None:
        yield
        return
    with gate:
        memory_check(start=True)
        yield
