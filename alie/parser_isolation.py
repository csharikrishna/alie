"""Linux binary-parser syscall restrictions, not a filesystem sandbox.

Use libseccomp's native syscall resolver (no hardcoded architecture syscall IDs).
The trusted interpreter has already started; no network descriptors are inherited
by the isolated worker. Deny creation of sockets and processes, and io_uring.
Windows uses the existing Job Object memory and process-count restrictions.
"""
import ctypes
import errno
import importlib.util
import sys
from .common import ContractError


def classify_parser_isolation(*, require_supported=False):
    """Classify OS-level binary-parser isolation primitives and fail closed if required.

    Windows Job Objects enforce memory and active-process ceilings only; they are
    never a complete filesystem or network sandbox.
    """
    if sys.platform == 'win32':
        has_pywin32 = (
            importlib.util.find_spec('win32api') is not None
            and importlib.util.find_spec('win32job') is not None
        )
        info = {
            'platform': 'win32',
            'supported': has_pywin32,
            'mechanism': 'windows_job_object',
            'memory_limit': has_pywin32,
            'active_process_limit': has_pywin32,
            'syscall_filter': False,
            'filesystem_sandbox': False,
            'network_sandbox': False,
            'complete_sandbox': False,
            'hostile_inputs_qualified': False,
            'classification': 'job_object_memory_and_process_limit_only' if has_pywin32 else 'unavailable',
        }
        if require_supported and not has_pywin32:
            raise ContractError('Windows Job Object containment unavailable; binary parser refused')
        return info
    if sys.platform.startswith('linux'):
        has_seccomp = False
        try:
            ctypes.CDLL('libseccomp.so.2')
            has_seccomp = True
        except OSError:
            has_seccomp = False
        info = {
            'platform': sys.platform,
            'supported': has_seccomp,
            'mechanism': 'linux_seccomp_rlimit',
            'memory_limit': True,
            'active_process_limit': True,
            'syscall_filter': has_seccomp,
            'filesystem_sandbox': False,
            'network_sandbox': has_seccomp,
            'complete_sandbox': False,
            'hostile_inputs_qualified': False,
            'classification': 'linux_seccomp_rlimit_only' if has_seccomp else 'libseccomp_unavailable',
        }
        if require_supported and not has_seccomp:
            raise ContractError('libseccomp unavailable; binary parser refused')
        return info
    info = {
        'platform': sys.platform,
        'supported': False,
        'mechanism': 'unsupported',
        'memory_limit': False,
        'active_process_limit': False,
        'syscall_filter': False,
        'filesystem_sandbox': False,
        'network_sandbox': False,
        'complete_sandbox': False,
        'hostile_inputs_qualified': False,
        'classification': 'unsupported_os',
    }
    if require_supported:
        raise ContractError('binary parser containment unsupported on this OS')
    return info


def restrict_linux_parser():
    if not sys.platform.startswith('linux'):
        raise ContractError('Linux parser restrictions require Linux')
    try:
        lib=ctypes.CDLL('libseccomp.so.2')
    except OSError as e:
        raise ContractError('libseccomp unavailable; binary parser refused') from e
    lib.seccomp_init.argtypes=[ctypes.c_uint32];lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_release.argtypes=[ctypes.c_void_p];lib.seccomp_release.restype=None
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint];lib.seccomp_rule_add.restype=ctypes.c_int
    lib.seccomp_attr_set.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_uint32];lib.seccomp_attr_set.restype=ctypes.c_int
    lib.seccomp_load.argtypes=[ctypes.c_void_p];lib.seccomp_load.restype=ctypes.c_int
    ctx=lib.seccomp_init(0x7fff0000) # SCMP_ACT_ALLOW
    if not ctx:raise ContractError('parser seccomp initialization failed')
    try:
        # SCMP_FLTATR_CTL_TSYNC: synchronize every existing thread.
        if lib.seccomp_attr_set(ctx,4,1)!=0:raise ContractError('parser seccomp thread synchronization unavailable')
        # Optional architecture-specific syscall aliases can be absent. Mandatory
        # syscalls must resolve; a failed rule is never silently ignored.
        required=('socket','socketpair','connect','bind','listen','accept','sendto','sendmsg','execve','clone','ptrace')
        optional=('accept4','socketcall','sendmmsg','fork','vfork','clone3','execveat','io_uring_setup','io_uring_enter','io_uring_register','process_vm_writev','pidfd_getfd')
        for name in (*required,*optional):
            nr=lib.seccomp_syscall_resolve_name(name.encode('ascii'))
            if nr==-1:
                if name in required:raise ContractError('mandatory parser restriction unavailable')
                continue
            if lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,nr,0)!=0:raise ContractError('parser seccomp rule unavailable')
        if lib.seccomp_load(ctx)!=0:raise ContractError('parser seccomp enforcement unavailable')
    finally:lib.seccomp_release(ctx)
