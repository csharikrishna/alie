from __future__ import annotations
import hashlib, json, os, re, stat, tempfile
from pathlib import Path

class ContractError(ValueError):
    """A fail-closed validation error."""

def strict_json(data: str | bytes):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ContractError('duplicate JSON key')
            result[key] = value
        return result
    def bad(_):
        raise ContractError('non-finite JSON number')
    import math
    if isinstance(data, bytes):
        data = data.decode("utf-8", errors="strict")
    try:
        value = json.loads(data, object_pairs_hook=pairs, parse_constant=bad)
    except ContractError:
        raise
    except (ValueError, TypeError, RecursionError, UnicodeError) as e:
        raise ContractError('invalid JSON syntax, depth or encoding') from e
    def check(v,depth=0):
        if depth>64:raise ContractError('JSON depth limit')
        if isinstance(v,str):
            try:v.encode('utf-8')
            except UnicodeError as e:raise ContractError('invalid Unicode scalar') from e
        if isinstance(v, float) and not math.isfinite(v):
            raise ContractError('non-finite JSON number')
        if isinstance(v, list):
            for x in v: check(x,depth+1)
        if isinstance(v, dict):
            for k,x in v.items():check(k,depth+1);check(x,depth+1)
    check(value)
    return value

def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')

def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()

def sha256_file(path: Path) -> str:
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def atomic_write(path: Path, data: bytes):
    path = Path(path).absolute()
    for part in (path, *path.parents):
        reject_link(part)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.alie-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        for attempt in range(10 if os.name == 'nt' else 1):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 9 or os.name != 'nt': raise
                import time; time.sleep(0.01)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def read_json(path: Path):
    return strict_json(path.read_bytes())

def reject_link(path: Path):
    """Reject symbolic links and Windows reparse points, including junctions.

    The operator-owned root must not be modified concurrently by another writer.
    This is a static path check, not a defense against a privileged local attacker.
    """
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400):
        raise ContractError('artifact link or reparse point forbidden')


def portable_parts(name: str) -> list[str]:
    if not isinstance(name, str) or not name or '\\' in name or ':' in name:
        raise ContractError('artifact path must be portable and relative')
    p = Path(name)
    # Windows aliases (ADS, device names, trailing spaces/dots) are unsafe on
    # the target host even when verification is performed on Linux.
    parts = name.split('/')
    if any(not part or part in ('.', '..') or part.rstrip(' .') != part
           or re.search(r'[<>"|?*\x00-\x1f]', part)
           or re.fullmatch(r'(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])', part.split('.')[0].rstrip(' '), re.I)
           for part in parts):
        raise ContractError('unsafe artifact path component')
    if p.is_absolute() or '..' in p.parts:
        raise ContractError('unsafe artifact path')
    return parts


def safe_relative(root: Path, name: str) -> Path:
    parts = portable_parts(name)
    root = Path(root).absolute()
    for parent in (root,*root.parents):reject_link(parent)
    current = root
    for part in parts:
        current = current / part
        reject_link(current)
    result = current.resolve()
    if not result.is_relative_to(root.resolve()):
        raise ContractError('artifact escapes root')
    return result

def require_sha(value: str, length=64):
    if not isinstance(value, str) or not re.fullmatch(f'[0-9a-f]{{{length}}}', value):
        raise ContractError('invalid hash')
    return value
