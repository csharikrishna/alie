"""Unified beginner-friendly CLI for ALIE Edge (``alie-edge`` / ``python -m alie.edge.cli``)."""
from __future__ import annotations

import argparse
from collections import deque
from collections.abc import Sequence
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any
from urllib.parse import urlsplit

import httpx
import psutil
import yaml

from .config import ENV_GATEWAY_API_KEY, load_config, normalize_upstream_urls

DEFAULT_STATE_DIR = Path.home() / ".alie" / "edge"
DEFAULT_UPSTREAM = "http://127.0.0.1:11434/v1"
DEFAULT_PORT = 8000
DEFAULT_OPENCODE_PORT = 4096
PID_START_DELTA_MAX_S = 60.0
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_OPENCODE_V1_RE = re.compile(r"\b1\.\d+\.\d+\b")
_FORBIDDEN_PROC_RE = re.compile(r"ollama|opencode", re.IGNORECASE)
_OWNED_CMDLINE_RE = re.compile(r"alie\.edge", re.IGNORECASE)
_REQUIRED_IMPORTS = ("httpx", "yaml", "psutil", "fastapi", "uvicorn", "jsonschema", "anyio")


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _venv_python(repo_root: Path | None = None) -> Path:
    root = repo_root or _repo_root()
    if os.name == "nt":
        return root / ".venv" / "Scripts" / "python.exe"
    return root / ".venv" / "bin" / "python"


def _active_python(repo_root: Path | None = None) -> Path:
    candidate = _venv_python(repo_root)
    return candidate if candidate.exists() else Path(sys.executable)


def _tags_url(upstream: str) -> str:
    _, root = normalize_upstream_urls(upstream)
    return f"{root}/api/tags"


def _is_loopback_host(host: str | None) -> bool:
    return (host or "").strip().lower() in _LOOPBACK_HOSTS


def _load_dpapi_key(key_file: Path) -> str:
    """Decrypt a same-user Windows DPAPI key file without printing or logging it."""
    if os.name != "nt":
        raise RuntimeError("DPAPI -KeyFile decryption is only supported on Windows; set ALIE_EDGE_API_KEY instead.")
    resolved = key_file.expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Key file not found: {resolved}")
    ps = shutil.which("powershell.exe") or shutil.which("powershell")
    if not ps:
        raise RuntimeError("PowerShell not found; cannot decrypt DPAPI key file.")
    script = (
        "$ErrorActionPreference='Stop';"
        f"$s=(Get-Content -LiteralPath '{str(resolved).replace(chr(39), chr(39)*2)}' -Raw).Trim()|ConvertTo-SecureString;"
        "$p=[System.Net.NetworkCredential]::new('', $s).Password;"
        "$s.Dispose();"
        "[Console]::Out.Write($p)"
    )
    proc = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", script],
                          capture_output=True, text=True, timeout=15)
    if proc.returncode != 0:
        raise RuntimeError("Failed to decrypt DPAPI key file (must be created by the same Windows user/machine).")
    key = proc.stdout.strip()
    if not key or not re.fullmatch(r"[!-~]+", key):
        raise RuntimeError("Decrypted DPAPI key is empty or contains invalid characters.")
    return key


def _resolve_api_key(key_file: str | Path | None) -> str | None:
    env_key = os.environ.get(ENV_GATEWAY_API_KEY)
    if env_key:
        return env_key
    if key_file:
        return _load_dpapi_key(Path(key_file))
    return None


def _state_paths(state_dir: Path) -> tuple[Path, Path, Path, Path]:
    return (
        state_dir / "edge.pid",
        state_dir / "edge.meta.json",
        state_dir / "edge.stdout.log",
        state_dir / "edge.stderr.log",
    )


def _read_pid_file(pid_file: Path) -> int | None:
    if not pid_file.is_file():
        return None
    raw = pid_file.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    if not raw:
        return None
    try:
        pid = int(raw[0].strip())
    except ValueError:
        return None
    return pid if pid > 0 else None


def _load_meta(meta_file: Path) -> dict[str, Any] | None:
    if not meta_file.is_file():
        return None
    try:
        data = json.loads(meta_file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _save_state(pid_file: Path, meta_file: Path, pid: int, meta: dict[str, Any]) -> None:
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(f"{pid}\n", encoding="ascii")
    meta_file.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


def _clear_state(pid_file: Path, meta_file: Path) -> None:
    for path in (pid_file, meta_file):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _parse_iso_timestamp(value: str) -> float:
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def check_pid_owned(pid: int, meta: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Verify a PID is strictly an owned ``alie.edge`` process before stopping."""
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return False, "not_running"
    except psutil.Error as exc:
        return False, f"Cannot inspect PID {pid}: {exc}"

    try:
        name = proc.name() or ""
    except psutil.Error as exc:
        return False, f"Cannot read process name for PID {pid}: {exc}"
    if _FORBIDDEN_PROC_RE.search(name):
        return False, f"Refusing to stop PID {pid}: process name '{name}' is protected (ollama/opencode)."

    try:
        cmdline = " ".join(proc.cmdline() or ())
    except psutil.Error as exc:
        return False, f"Refusing to stop PID {pid} ('{name}'): command line unavailable ({exc})."
    if not cmdline.strip():
        return False, f"Refusing to stop PID {pid} ('{name}'): command line is empty; cannot verify ownership."
    if not _OWNED_CMDLINE_RE.search(cmdline):
        return False, f"Refusing to stop PID {pid} ('{name}'): command line does not match 'alie.edge'."

    if meta and meta.get("started_at"):
        try:
            expected_ts = _parse_iso_timestamp(str(meta["started_at"]))
            actual_ts = float(proc.create_time())
            delta = abs(actual_ts - expected_ts)
            if delta > PID_START_DELTA_MAX_S:
                return (
                    False,
                    f"Refusing to stop PID {pid}: creation-time delta {delta:.1f}s exceeds {PID_START_DELTA_MAX_S:.0f}s (possible PID reuse).",
                )
        except (ValueError, TypeError, psutil.Error):
            pass
    return True, name


def _listening_entries(port: int) -> list[tuple[str, int | None]]:
    """Return ``(local_ip, pid)`` tuples for TCP listeners on ``port``."""
    results: list[tuple[str, int | None]] = []
    try:
        for conn in psutil.net_connections(kind="tcp"):
            if conn.status == psutil.CONN_LISTEN and conn.laddr and conn.laddr.port == port:
                results.append((conn.laddr.ip, conn.pid))
    except psutil.Error:
        pass
    return results


def _tail_lines(path: Path, count: int) -> list[str]:
    if count <= 0:
        return []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        return list(deque(handle, maxlen=count))


def _print_table(rows: list[tuple[str, str, str]]) -> None:
    if not rows:
        return
    w0 = max(len("Check"), max(len(r[0]) for r in rows))
    w1 = max(len("Status"), max(len(r[1]) for r in rows))
    print(f"{'Check':<{w0}}  {'Status':<{w1}}  Detail")
    print(f"{'-' * w0}  {'-' * w1}  {'-' * 40}")
    for check, status, detail in rows:
        print(f"{check:<{w0}}  {status:<{w1}}  {detail}")


def _gpu_summary() -> tuple[str, str]:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return "WARN", "nvidia-smi not found"
    try:
        proc = subprocess.run(
            [smi, "--query-gpu=name,memory.used,memory.free,memory.total,temperature.gpu,utilization.gpu",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return "OK", proc.stdout.strip().splitlines()[0].strip()
        return "WARN", (proc.stderr or proc.stdout or "nvidia-smi failed").strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return "WARN", str(exc)


def _ram_summary() -> tuple[str, str]:
    try:
        vm = psutil.virtual_memory()
        free_gb = vm.available / (1024 ** 3)
        total_gb = vm.total / (1024 ** 3)
        sw = psutil.swap_memory()
        swap_free_gb = sw.free / (1024 ** 3)
        status = "WARN" if free_gb < 2.0 else "OK"
        return status, f"Free RAM: {free_gb:.2f} / {total_gb:.2f} GB | Free Swap: {swap_free_gb:.2f} GB"
    except psutil.Error as exc:
        return "WARN", str(exc)


def _pip_install_editable(python_exe: Path, repo_root: Path, extras: str) -> int:
    constraints = repo_root / "config" / "python-constraints.txt"
    if not constraints.is_file():
        print(f"ERROR: constraints file not found: {constraints}", file=sys.stderr)
        return 1
    target = f".[{extras.strip()}]" if extras and extras.strip() else "."
    cmd = [str(python_exe), "-m", "pip", "install", "-c", str(constraints), "-e", target]
    print(f"Running: {' '.join(cmd)}")
    return subprocess.run(cmd, cwd=repo_root).returncode


def _print_external_hints() -> None:
    print("")
    print("External prerequisites (never auto-installed or auto-downloaded):")
    print("  1. Ollama:   https://ollama.com/download  (bind to 127.0.0.1:11434; pull your model explicitly)")
    print("  2. OpenCode: install OpenCode v1 (1.x.x required; v2 is not compatible with ALIE Edge profiles)")
    print("  3. Verify:   alie-edge doctor")


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------


def cmd_install(args: argparse.Namespace) -> int:
    if sys.version_info < (3, 11):
        print(f"ERROR: Python >= 3.11 required (running {sys.version.split()[0]}).", file=sys.stderr)
        return 1
    repo = _repo_root()
    venv_dir = repo / ".venv"
    venv_py = _venv_python(repo)
    if not venv_py.exists():
        print(f"Creating virtual environment at {venv_dir} ...")
        rc = subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], cwd=repo).returncode
        if rc != 0:
            print("ERROR: failed to create .venv.", file=sys.stderr)
            return rc
    else:
        print(f"Using existing virtual environment at {venv_dir}.")

    rc = _pip_install_editable(venv_py, repo, args.extras)
    if rc != 0:
        return rc
    print("ALIE Edge installation complete.")
    _print_external_hints()
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    rows: list[tuple[str, str, str]] = []
    failed = False

    def add(name: str, status: str, detail: str) -> None:
        nonlocal failed
        if status == "FAIL":
            failed = True
        rows.append((name, status, detail))

    # Python version
    py_ver = ".".join(str(x) for x in sys.version_info[:3])
    if sys.version_info >= (3, 11):
        add("Python", "OK", f"{py_ver} ({sys.executable})")
    else:
        add("Python", "FAIL", f"{py_ver} < 3.11 required")

    # Core dependencies
    missing: list[str] = []
    for mod in _REQUIRED_IMPORTS:
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        add("Dependencies", "FAIL", f"Missing: {', '.join(missing)}")
    else:
        add("Dependencies", "OK", f"All {len(_REQUIRED_IMPORTS)} core packages importable")

    # OpenCode v1 check
    opencode = shutil.which("opencode")
    if not opencode:
        add("OpenCode v1", "FAIL" if args.mode == "client" else "WARN", "opencode not found in PATH")
    else:
        try:
            proc = subprocess.run([opencode, "--version"], capture_output=True, text=True, timeout=10)
            ver_out = (proc.stdout or proc.stderr or "").strip()
            if proc.returncode == 0 and _OPENCODE_V1_RE.search(ver_out):
                add("OpenCode v1", "OK", ver_out)
            else:
                add("OpenCode v1", "FAIL", f"Expected v1 (1.x.x), got: {ver_out or f'exit {proc.returncode}'}")
        except (OSError, subprocess.SubprocessError) as exc:
            add("OpenCode v1", "FAIL", str(exc))

    # Config-derived defaults
    upstream = args.upstream or DEFAULT_UPSTREAM
    port = args.port
    if args.config:
        try:
            cfg = load_config(args.config)
            if args.upstream is None:
                upstream = cfg.upstream_base_url
            if port is None:
                port = cfg.port
        except Exception as exc:
            add("Config", "FAIL", str(exc))
    if port is None:
        port = DEFAULT_PORT

    # Upstream checks (skip for thin client)
    if args.mode != "client":
        tags = _tags_url(upstream)
        parsed = urlsplit(tags)
        upstream_port = parsed.port or (443 if parsed.scheme == "https" else 80)

        # Loopback-only listener check
        listeners = _listening_entries(upstream_port)
        non_loop = [ip for ip, _ in listeners if not _is_loopback_host(ip)]
        if non_loop:
            add("Ollama Loopback", "FAIL", f"Port {upstream_port} listening beyond loopback: {', '.join(sorted(set(non_loop)))}")
        elif listeners:
            add("Ollama Loopback", "OK", f"Port {upstream_port} bound to loopback only")
        else:
            add("Ollama Loopback", "WARN", f"No listener detected on port {upstream_port}")

        # Passive /api/tags probe
        try:
            with httpx.Client(timeout=3.0, trust_env=False, follow_redirects=False) as client:
                resp = client.get(tags)
            if resp.status_code == 200:
                models = resp.json().get("models", []) if resp.headers.get("content-type", "").startswith("application/json") else []
                add("Ollama /api/tags", "OK", f"HTTP 200 ({len(models)} models)")
            else:
                add("Ollama /api/tags", "FAIL", f"HTTP {resp.status_code} from {tags}")
        except (httpx.HTTPError, ValueError) as exc:
            add("Ollama /api/tags", "FAIL", f"{tags}: {exc}")

        # Optional read-only num_ctx check
        if args.model:
            try:
                from .ollama_context import check_model_context
                cfg = load_config(args.config, overrides={"upstream_base_url": upstream, "context_window": args.context})
                check_model_context(cfg, args.model, fix=False)
                add("Model num_ctx", "OK", f"{args.model} satisfies >= {cfg.context_window}")
            except Exception as exc:
                add("Model num_ctx", "FAIL", str(exc))

        # Edge port availability
        port_listeners = _listening_entries(port)
        if port_listeners:
            owners = ", ".join(str(p) for _, p in port_listeners if p is not None) or "unknown"
            add(f"Port {port}", "WARN", f"Already in use by PID(s): {owners}")
        else:
            add(f"Port {port}", "OK", "Available")

    # Key presence (never print values!)
    if args.mode in ("server", "client") or args.key_file:
        if os.environ.get(ENV_GATEWAY_API_KEY):
            add("API Key", "OK", f"{ENV_GATEWAY_API_KEY} is set in environment (value hidden)")
        elif args.key_file:
            kf = Path(args.key_file).expanduser()
            if kf.is_file():
                add("API Key", "OK", f"DPAPI key file exists: {kf} (value hidden)")
            else:
                add("API Key", "FAIL", f"Key file not found: {kf}")
        else:
            add("API Key", "FAIL", f"Set {ENV_GATEWAY_API_KEY} or pass --key-file")

    if args.mode == "server":
        add("Firewall Reminder", "INFO", "Ensure Windows Firewall restricts Edge port to private LAN/Tailscale peers only")

    _print_table(rows)
    return 1 if failed else 0


def cmd_setup(args: argparse.Namespace) -> int:
    setup_args = [
        str(_active_python()), "-m", "alie.edge.setup",
        "--workspace", str(args.workspace),
        "--context", str(args.context),
        "--output", str(args.output),
        "--port", str(args.port),
        "--upstream", args.upstream,
        "--backend", args.backend,
    ]
    if args.model:
        setup_args.extend(["--model", args.model])
    if args.state_dir:
        setup_args.extend(["--state-dir", str(args.state_dir)])
    if args.online:
        setup_args.append("--online")
    if args.parallel_search:
        setup_args.append("--parallel-search")
    if args.fix_ollama_ctx:
        setup_args.append("--fix-ollama-ctx")
    if args.mode == "server":
        if not args.bind_host or _is_loopback_host(args.bind_host):
            print("ERROR: --mode server requires a non-loopback private IPv4 --bind-host (or 0.0.0.0 with --advertise-host).", file=sys.stderr)
            return 1
        setup_args.extend(["--bind-host", args.bind_host, "--auth"])
        if args.advertise_host:
            setup_args.extend(["--advertise-host", args.advertise_host])
    else:
        if args.bind_host:
            setup_args.extend(["--bind-host", args.bind_host])
        if args.auth:
            setup_args.append("--auth")

    return subprocess.run(setup_args, cwd=_repo_root()).returncode


def _launch_edge_process(
    cmd: list[str],
    state_dir: Path,
    meta_base: dict[str, Any],
    *,
    foreground: bool,
    env: dict[str, str] | None = None,
) -> int:
    state_dir.mkdir(parents=True, exist_ok=True)
    pid_file, meta_file, out_log, err_log = _state_paths(state_dir)
    repo = _repo_root()
    started_at = datetime.now(timezone.utc).isoformat()

    if foreground:
        proc = subprocess.Popen(cmd, cwd=repo, env=env)
        meta = {**meta_base, "pid": proc.pid, "run_mode": "foreground", "started_at": started_at}
        _save_state(pid_file, meta_file, proc.pid, meta)
        try:
            return proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
            return 130
        finally:
            _clear_state(pid_file, meta_file)

    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True

    with out_log.open("ab") as stdout_f, err_log.open("ab") as stderr_f:
        proc = subprocess.Popen(cmd, cwd=repo, env=env, stdout=stdout_f, stderr=stderr_f, **kwargs)
    meta = {
        **meta_base,
        "pid": proc.pid,
        "run_mode": "background",
        "stdout_log": str(out_log),
        "stderr_log": str(err_log),
        "started_at": started_at,
    }
    _save_state(pid_file, meta_file, proc.pid, meta)
    print(f"ALIE Edge started in background (PID {proc.pid}).")
    print(f"State: {pid_file}")
    print(f"Logs:  {out_log} | {err_log}")
    return 0


def _ensure_not_running(state_dir: Path, port: int) -> str | None:
    pid_file, meta_file, _, _ = _state_paths(state_dir)
    existing_pid = _read_pid_file(pid_file)
    if existing_pid is not None and psutil.pid_exists(existing_pid):
        return f"ALIE Edge appears to be already running (PID {existing_pid}). Run 'alie-edge stop' first."
    listeners = _listening_entries(port)
    if listeners:
        owners = ", ".join(str(p) for _, p in listeners if p is not None) or "unknown"
        return f"Port {port} is already in use by PID(s): {owners}."
    return None


def _start_single(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser().resolve()
    port = args.port
    upstream = args.upstream
    if args.config:
        cfg = load_config(args.config)
        if port is None:
            port = cfg.port
        if upstream is None:
            upstream = cfg.upstream_base_url
    port = port or DEFAULT_PORT
    upstream = upstream or DEFAULT_UPSTREAM

    err = _ensure_not_running(state_dir, port)
    if err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 1

    py = _active_python()
    cmd = [str(py), "-m", "alie.edge", "--port", str(port), "--upstream", upstream]
    if args.config:
        cmd.extend(["--config", str(Path(args.config).expanduser().resolve())])
    else:
        cmd.extend(["--host", "127.0.0.1"])
    if args.context_window and args.context_window > 0:
        cmd.extend(["--context-window", str(args.context_window)])
    if args.profile == "online":
        cmd.append("--enable-web-rag")
    else:
        cmd.append("--offline")
    if args.enable_memory:
        mem_db = args.memory_db or str(state_dir / "edge-memory.sqlite")
        cmd.extend(["--enable-memory", "--memory-db", mem_db])
    elif args.memory_db:
        print("ERROR: --memory-db requires --enable-memory.", file=sys.stderr)
        return 1

    meta_base: dict[str, Any] = {
        "mode": "single",
        "profile": args.profile,
        "port": port,
        "upstream": upstream,
        "config": str(Path(args.config).expanduser().resolve()) if args.config else None,
        "context_window": args.context_window,
        "enable_memory": bool(args.enable_memory),
        "memory_db": args.memory_db,
        "python": str(py),
    }

    print(f"Starting ALIE Edge (mode=single, profile={args.profile}, port={port}) ...")
    rc = _launch_edge_process(cmd, state_dir, meta_base, foreground=args.foreground)
    if rc == 0 and not args.foreground:
        print(f"Dashboard: http://127.0.0.1:{port}/dashboard")
        print(f"OpenCode Web hint: opencode web --hostname 127.0.0.1 --port {args.opencode_port}")
        if args.run_opencode:
            opencode = shutil.which("opencode")
            if not opencode:
                print("ERROR: opencode not found in PATH.", file=sys.stderr)
                return 1
            cwd = Path(args.workspace).expanduser().resolve() if args.workspace else Path.cwd()
            return subprocess.run([opencode, "web", "--hostname", "127.0.0.1", "--port", str(args.opencode_port)], cwd=cwd).returncode
    return rc


def _start_server(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser().resolve()
    config_path = Path(args.config).expanduser().resolve()
    profile_path = Path(args.profile).expanduser().resolve() if args.profile else (config_path.parent / "opencode.laptop-remote.json")

    prev_key = os.environ.get(ENV_GATEWAY_API_KEY)
    try:
        key = _resolve_api_key(args.key_file)
        if not key:
            print(f"ERROR: Set {ENV_GATEWAY_API_KEY} or pass --key-file.", file=sys.stderr)
            return 1
        os.environ[ENV_GATEWAY_API_KEY] = key

        from .remote import load_remote_pair
        cfg, endpoint, model = load_remote_pair(config_path, profile_path, allow_wildcard=args.allow_wildcard)
        upstream_port = urlsplit(cfg.upstream_root_url).port or args.upstream_port
        listeners = _listening_entries(upstream_port)
        if not any(ip == "127.0.0.1" for ip, _ in listeners):
            print(f"ERROR: Start the inference runtime on 127.0.0.1:{upstream_port} before launching server mode.", file=sys.stderr)
            return 1
        if any(not _is_loopback_host(ip) for ip, _ in listeners):
            print(f"ERROR: Upstream port {upstream_port} is listening beyond loopback. Refusing to start.", file=sys.stderr)
            return 1

        err = _ensure_not_running(state_dir, cfg.port)
        if err:
            print(f"ERROR: {err}", file=sys.stderr)
            return 1

        py = _active_python()
        cmd = [
            str(py), "-m", "alie.edge.remote",
            "--config", str(config_path),
            "--profile", str(profile_path),
            "--expected-upstream-port", str(upstream_port),
        ]
        if args.allow_wildcard:
            cmd.append("--allow-wildcard")

        env = os.environ.copy()
        env[ENV_GATEWAY_API_KEY] = key
        meta_base: dict[str, Any] = {
            "mode": "server",
            "config": str(config_path),
            "profile": str(profile_path),
            "port": cfg.port,
            "upstream": cfg.upstream_base_url,
            "upstream_port": upstream_port,
            "allow_wildcard": bool(args.allow_wildcard),
            "key_file": str(Path(args.key_file).expanduser().resolve()) if args.key_file else None,
            "model": model,
            "endpoint": endpoint,
            "python": str(py),
        }
        print(f"Starting ALIE Edge (mode=server, bind={cfg.host}:{cfg.port}, model={model}) ...")
        return _launch_edge_process(cmd, state_dir, meta_base, foreground=args.foreground, env=env)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        if prev_key is None:
            os.environ.pop(ENV_GATEWAY_API_KEY, None)
        else:
            os.environ[ENV_GATEWAY_API_KEY] = prev_key


def _start_client(args: argparse.Namespace) -> int:
    profile_path = Path(args.profile).expanduser().resolve()
    workspace = Path(args.workspace).expanduser().resolve() if args.workspace else Path.cwd()
    script = _repo_root() / "scripts" / "edge" / "Start-OpenCode-Laptop.ps1"
    if os.name == "nt" and script.is_file():
        ps = shutil.which("powershell.exe") or shutil.which("powershell")
        if ps:
            cmd = [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                   "-Profile", str(profile_path), "-Workspace", str(workspace), "-Port", str(args.port)]
            if args.key_file:
                cmd.extend(["-KeyFile", str(Path(args.key_file).expanduser().resolve())])
            return subprocess.run(cmd).returncode
    print("Thin client launcher (PowerShell, no Python required on laptop):")
    print(f"  .\\scripts\\edge\\Start-OpenCode-Laptop.ps1 -Profile '{profile_path}' -Workspace '{workspace}' -Port {args.port}")
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    if args.start_mode == "single":
        return _start_single(args)
    if args.start_mode == "server":
        return _start_server(args)
    return _start_client(args)


def cmd_stop(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser().resolve()
    pid_file, meta_file, _, _ = _state_paths(state_dir)
    if not pid_file.is_file():
        print(f"No PID file found at '{pid_file}'. ALIE Edge is not tracked as running.")
        return 0

    pid = _read_pid_file(pid_file)
    if pid is None:
        print(f"WARNING: Invalid PID content in '{pid_file}'. Removing stale PID file.", file=sys.stderr)
        _clear_state(pid_file, meta_file)
        return 1

    meta = _load_meta(meta_file)
    owned, detail = check_pid_owned(pid, meta)
    if detail == "not_running":
        print(f"Process PID {pid} is not running. Cleaning up stale PID file.")
        _clear_state(pid_file, meta_file)
        return 0
    if not owned:
        print(f"ERROR: {detail}", file=sys.stderr)
        return 1

    print(f"Stopping ALIE Edge PID {pid} ({detail}) ...")
    try:
        proc = psutil.Process(pid)
        proc.terminate()
        try:
            proc.wait(timeout=args.timeout)
        except psutil.TimeoutExpired:
            print(f"WARNING: PID {pid} did not exit within {args.timeout}s; forcing stop.", file=sys.stderr)
            proc.kill()
            proc.wait(timeout=5)
    except psutil.NoSuchProcess:
        pass
    finally:
        _clear_state(pid_file, meta_file)
    print(f"ALIE Edge PID {pid} stopped cleanly.")
    return 0


def cmd_restart(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser().resolve()
    _, meta_file, _, _ = _state_paths(state_dir)
    saved = _load_meta(meta_file)
    if not saved:
        print(f"ERROR: No saved metadata at '{meta_file}'. Run 'alie-edge start' first.", file=sys.stderr)
        return 1

    stop_rc = cmd_stop(argparse.Namespace(state_dir=state_dir, timeout=args.timeout))
    if stop_rc != 0:
        return stop_rc

    mode = saved.get("mode", "single")
    if mode == "server":
        start_ns = argparse.Namespace(
            state_dir=state_dir,
            config=saved.get("config"),
            profile=saved.get("profile"),
            key_file=args.key_file or saved.get("key_file"),
            upstream_port=saved.get("upstream_port", 11434),
            allow_wildcard=bool(saved.get("allow_wildcard", False)),
            foreground=args.foreground,
        )
        return _start_server(start_ns)

    start_ns = argparse.Namespace(
        state_dir=state_dir,
        config=saved.get("config"),
        profile=saved.get("profile", "offline"),
        port=saved.get("port", DEFAULT_PORT),
        upstream=saved.get("upstream", DEFAULT_UPSTREAM),
        context_window=saved.get("context_window"),
        enable_memory=bool(saved.get("enable_memory", False)),
        memory_db=saved.get("memory_db"),
        opencode_port=DEFAULT_OPENCODE_PORT,
        workspace=None,
        run_opencode=False,
        foreground=args.foreground,
    )
    return _start_single(start_ns)


def cmd_status(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser().resolve()
    pid_file, meta_file, _, _ = _state_paths(state_dir)

    host = args.host
    port = args.port
    upstream = args.upstream
    project_id = args.project_id
    if args.config:
        cfg = load_config(args.config)
        if host is None:
            host = "127.0.0.1" if cfg.host in ("0.0.0.0", "::") else cfg.host
        if port is None:
            port = cfg.port
        if upstream is None:
            upstream = cfg.upstream_base_url
        if project_id is None:
            project_id = cfg.default_project_id
    host = host or "127.0.0.1"
    port = port or DEFAULT_PORT
    upstream = upstream or DEFAULT_UPSTREAM

    rows: list[tuple[str, str, str]] = []
    unhealthy = False

    # PID liveness
    pid = _read_pid_file(pid_file)
    if pid is None:
        rows.append(("Process (PID)", "WARN", "No tracked Edge PID"))
    else:
        meta = _load_meta(meta_file)
        owned, detail = check_pid_owned(pid, meta)
        if owned:
            rows.append(("Process (PID)", "OK", f"PID {pid} ({detail}) running"))
        elif detail == "not_running":
            rows.append(("Process (PID)", "WARN", f"Stale PID file ({pid} not running)"))
        else:
            rows.append(("Process (PID)", "WARN", detail))

    headers: dict[str, str] = {}
    key_error: str | None = None
    try:
        api_key = _resolve_api_key(args.key_file)
    except Exception as exc:
        api_key = None
        key_error = str(exc)
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if project_id:
        headers["x-alie-project-id"] = project_id

    if key_error:
        rows.append(("API Key", "FAIL", key_error))
        unhealthy = True

    edge_base = f"http://{host}:{port}"
    tags = _tags_url(upstream)

    with httpx.Client(timeout=args.timeout, trust_env=False, follow_redirects=False) as client:
        for label, url, req_headers in (
            ("Edge /health", f"{edge_base}/health", headers),
            ("Edge /ready", f"{edge_base}/ready", headers),
            ("Edge /v1/models", f"{edge_base}/v1/models", headers),
            ("Ollama /api/tags (passive)", tags, {}),
        ):
            try:
                resp = client.get(url, headers=req_headers)
                snippet = " ".join((resp.text or "").split())
                if len(snippet) > 70:
                    snippet = snippet[:70] + "..."
                if 200 <= resp.status_code < 300:
                    rows.append((label, "OK", f"HTTP {resp.status_code} | {snippet}"))
                else:
                    unhealthy = True
                    rows.append((label, "FAIL", f"HTTP {resp.status_code} | {snippet}"))
            except httpx.HTTPError as exc:
                unhealthy = True
                rows.append((label, "FAIL", str(exc)))

    gpu_status, gpu_detail = _gpu_summary()
    rows.append(("GPU (nvidia-smi)", gpu_status, gpu_detail))
    ram_status, ram_detail = _ram_summary()
    rows.append(("RAM / Swap", ram_status, ram_detail))

    _print_table(rows)
    return 1 if unhealthy else 0


def cmd_logs(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser().resolve()
    _, _, out_log, err_log = _state_paths(state_dir)
    target = err_log if args.stderr else out_log
    if not target.is_file():
        print(f"ERROR: Log file not found: {target}", file=sys.stderr)
        return 1

    for line in _tail_lines(target, args.lines):
        print(line, end="")
    if not args.follow:
        return 0

    try:
        with target.open("r", encoding="utf-8", errors="replace") as handle:
            handle.seek(0, os.SEEK_END)
            while True:
                line = handle.readline()
                if line:
                    print(line, end="", flush=True)
                else:
                    time.sleep(0.25)
    except KeyboardInterrupt:
        return 0


def cmd_test(args: argparse.Namespace) -> int:
    repo = _repo_root()
    py = _active_python(repo)
    if args.mode == "unit":
        files = sorted(str(p) for p in (repo / "tests").glob("test_edge_*.py"))
        if not files:
            print("ERROR: No tests/test_edge_*.py files found.", file=sys.stderr)
            return 1
        return subprocess.run([str(py), "-m", "pytest", *files, "-q"], cwd=repo).returncode

    if not args.model:
        print(f"ERROR: --mode {args.mode} requires --model.", file=sys.stderr)
        return 1
    cmd = [
        str(py), "-m", "alie.edge.rehearsal",
        "--model", args.model,
        "--context", str(args.context),
        "--output", str(args.output),
        "--reasoning-profile", args.reasoning_profile,
    ]
    if args.mode == "smoke":
        cmd.append("--smoke-only")
    if args.online:
        cmd.append("--online")
    if args.parallel_search:
        cmd.append("--parallel-search")
    return subprocess.run(cmd, cwd=repo).returncode


def cmd_update(args: argparse.Namespace) -> int:
    repo = _repo_root()
    git = shutil.which("git")
    if not git:
        print("ERROR: git not found in PATH.", file=sys.stderr)
        return 1
    status = subprocess.run([git, "status", "--porcelain"], cwd=repo, capture_output=True, text=True)
    if status.returncode != 0:
        print(f"ERROR: git status failed: {status.stderr.strip()}", file=sys.stderr)
        return 1
    if status.stdout.strip():
        print("ERROR: Working tree is dirty. Commit or stash changes before running 'alie-edge update'.", file=sys.stderr)
        return 1

    print("Working tree is clean. Reinstalling editable package with constraints ...")
    py = _active_python(repo)
    rc = _pip_install_editable(py, repo, args.extras)
    if rc != 0:
        return rc
    if args.skip_doctor:
        return 0
    print("\nRunning read-only doctor check ...")
    return cmd_doctor(argparse.Namespace(
        mode="single", config=None, profile=None, upstream=None,
        model=None, port=DEFAULT_PORT, context=16384, key_file=None,
    ))


# ---------------------------------------------------------------------------
# Parser & entrypoint
# ---------------------------------------------------------------------------


def cmd_model(args: argparse.Namespace) -> int:
    """List local Ollama models, inspect HF GGUF variants, or pull a quant."""
    import asyncio
    from .hf_models import (
        detect_total_vram_mib,
        inspect_hf_ggufs,
        list_local_ollama_models,
        parse_hf_ref,
        search_hf_models,
        stream_ollama_pull,
    )

    upstream = (args.upstream or DEFAULT_UPSTREAM).rstrip("/")
    root = upstream[:-3] if upstream.endswith("/v1") else upstream
    sub = args.model_cmd

    if sub == "list":
        try:
            data = asyncio.run(list_local_ollama_models(root))
        except Exception as exc:
            print(f"[ERROR] Could not query Ollama at {root}: {exc}")
            return 1
        loaded = data.get("loaded") or []
        if loaded:
            for row in loaded:
                pct = f"{round((row['vram_fraction'] or 0) * 100)}%" if row.get("vram_fraction") is not None else "—"
                print(f"Loaded slot : {row.get('name')} | ctx={row.get('context_length')} | VRAM={row.get('vram_gib')} GiB ({pct})")
        else:
            print("Loaded slot : idle")
        print("Installed   :")
        for row in data.get("installed") or []:
            print(f"  - {row.get('name')} ({row.get('size_gib')} GiB)")
        return 0

    if sub == "search":
        try:
            res = asyncio.run(search_hf_models(args.query, limit=args.limit))
        except Exception as exc:
            print(f"[ERROR] Search failed: {exc}")
            return 1
        print(f"Hugging Face Hub results for '{res['query']}' ({res['count']}):")
        for row in res.get("results") or []:
            print(f"  - {row['id']} ({row['downloads']} downloads, {row['likes']} likes) — {row['url']}")
        return 0

    if sub == "inspect":
        vram = detect_total_vram_mib()
        try:
            res = asyncio.run(inspect_hf_ggufs(args.url, total_vram_mib=vram))
        except Exception as exc:
            print(f"[ERROR] Inspect failed: {exc}")
            return 1
        print(f"Repo: {res['repo_id']} ({res['count']} GGUF files)" + (f" | GPU VRAM: {round(res['total_vram_mib'])} MiB" if res.get("total_vram_mib") else ""))
        rec = res.get("recommended")
        for v in res.get("variants") or []:
            mark = " [recommended]" if rec and v["filename"] == rec["filename"] else ""
            print(f"  - {v['filename']} | quant={v['quant'] or '—'} | {v['size_gib']} GiB | {v['vram_fit']}{mark}")
            print(f"      ollama tag: {v['ollama_tag']}")
        return 0

    if sub == "pull":
        try:
            ref = parse_hf_ref(args.url)
            tag = ref.ollama_tag(args.quant)
        except ValueError as exc:
            print(f"[ERROR] {exc}")
            return 1
        print(f"Pulling {tag} into Ollama at {root} ...")

        async def _run_pull() -> int:
            last_pct = -1.0
            async for ev in stream_ollama_pull(root, tag):
                if ev.get("status") == "error":
                    print(f"[ERROR] {ev.get('error')}")
                    return 1
                pct = ev.get("percent")
                if pct is not None:
                    if pct - last_pct >= 5.0 or pct >= 100.0:
                        last_pct = pct
                        print(f"  {ev['status']}: {pct}%")
                else:
                    print(f"  {ev['status']}")
            return 0

        try:
            rc = asyncio.run(_run_pull())
        except Exception as exc:
            print(f"[ERROR] Pull failed: {exc}")
            return 1
        if rc == 0:
            print(f"[OK] Ready in Ollama: {tag}")
        return rc

    return 1


def cmd_bench(args: argparse.Namespace) -> int:
    """Compare Direct Ollama vs ALIE Edge side-by-side on this machine."""
    import statistics
    import httpx
    from .benchmark import measure

    direct_url = (args.direct or DEFAULT_UPSTREAM).rstrip("/")
    edge_url = (args.edge or f"http://127.0.0.1:{DEFAULT_PORT}/v1").rstrip("/")
    key = os.environ.get("ALIE_EDGE_API_KEY")
    if args.key_file:
        try:
            key = _read_dpapi_key(Path(args.key_file))
        except Exception as exc:
            print(f"[ERROR] Could not read key file: {exc}")
            return 1
    payload = {
        "model": args.model,
        "messages": [{"role": "user", "content": "Return exactly READY. No other text."}],
        "max_tokens": 64,
        "temperature": 0,
        "stream": True,
        "stream_options": {"include_usage": True},
        "reasoning_effort": "none",
    }
    direct_samples: list[dict[str, Any]] = []
    edge_samples: list[dict[str, Any]] = []
    with httpx.Client(timeout=120.0, trust_env=False, follow_redirects=False) as client:
        # Warm both paths once so comparison reflects steady-state residency.
        for target_url, tok in ((direct_url, None), (edge_url, key)):
            try:
                measure(client, target_url, payload, tok)
            except Exception as exc:
                print(f"[ERROR] Warm-up failed for {target_url}: {exc}")
                return 1
        for i in range(args.runs):
            order = [("direct", direct_url, None, direct_samples), ("edge", edge_url, key, edge_samples)]
            if i % 2 == 1:
                order.reverse()
            for name, url, tok, bucket in order:
                try:
                    sample = measure(client, url, payload, tok)
                    bucket.append(sample)
                except Exception as exc:
                    print(f"[ERROR] {name} run {i+1} failed: {exc}")
                    return 1

    def _stats(rows: list[dict[str, Any]]) -> tuple[float, float, int, int]:
        ttfts = [r["ttft_ms"] for r in rows if r.get("ttft_ms") is not None]
        totals = [r["total_ms"] for r in rows if r.get("total_ms") is not None]
        cached = sum(int((r.get("usage") or {}).get("cached_tokens") or 0) for r in rows)
        prompts = sum(int((r.get("usage") or {}).get("prompt_tokens") or 0) for r in rows)
        return (
            round(statistics.median(ttfts), 2) if ttfts else 0.0,
            round(statistics.median(totals), 2) if totals else 0.0,
            cached,
            prompts,
        )

    d_ttft, d_tot, d_c, d_p = _stats(direct_samples)
    e_ttft, e_tot, e_c, e_p = _stats(edge_samples)
    print(f"ALIE Edge vs Direct Ollama ({args.model}, {args.runs} alternating warm pairs)")
    print(f"{'Path':<10} {'Median TTFT':>14} {'Median Total':>14} {'Cached/Prompt':>16}")
    print("-" * 58)
    print(f"{'Direct':<10} {d_ttft:>11.2f} ms {d_tot:>11.2f} ms {f'{d_c}/{d_p}':>16}")
    print(f"{'ALIE Edge':<10} {e_ttft:>11.2f} ms {e_tot:>11.2f} ms {f'{e_c}/{e_p}':>16}")
    print(f"Delta TTFT: {e_ttft - d_ttft:+.2f} ms | Delta Total: {e_tot - d_tot:+.2f} ms")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="alie-edge",
        description="Unified DX CLI for ALIE Edge (install, doctor, setup, start, stop, status, logs, test, update).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # install
    p_install = sub.add_parser("install", help="Create .venv (if missing) and install ALIE Edge with constraints.")
    p_install.add_argument("--extras", default="test,windows", help="Comma-separated optional extras (default: test,windows).")
    p_install.set_defaults(func=cmd_install)

    # doctor
    p_doctor = sub.add_parser("doctor", help="Read-only preflight checks (exits non-zero on failure).")
    p_doctor.add_argument("--mode", choices=("single", "server", "client"), default="single")
    p_doctor.add_argument("--config", default=None)
    p_doctor.add_argument("--profile", default=None)
    p_doctor.add_argument("--upstream", default=None)
    p_doctor.add_argument("--model", default=None)
    p_doctor.add_argument("--port", type=int, default=None)
    p_doctor.add_argument("--context", type=int, default=16384)
    p_doctor.add_argument("--key-file", default=None)
    p_doctor.set_defaults(func=cmd_doctor)

    # setup
    p_setup = sub.add_parser("setup", help="Generate isolated Edge + OpenCode config (thin wrapper over alie.edge.setup).")
    p_setup.add_argument("--mode", choices=("single", "server"), required=True)
    p_setup.add_argument("--workspace", required=True)
    p_setup.add_argument("--model", default=None)
    p_setup.add_argument("--bind-host", default=None)
    p_setup.add_argument("--advertise-host", default=None)
    p_setup.add_argument("--context", type=int, default=16384)
    p_setup.add_argument("--output", type=int, default=1024)
    p_setup.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_setup.add_argument("--upstream", default=DEFAULT_UPSTREAM)
    p_setup.add_argument("--backend", choices=("ollama", "llamacpp"), default="ollama")
    p_setup.add_argument("--online", action="store_true")
    p_setup.add_argument("--parallel-search", action="store_true")
    p_setup.add_argument("--fix-ollama-ctx", action="store_true")
    p_setup.add_argument("--auth", action="store_true")
    p_setup.add_argument("--state-dir", default=None)
    p_setup.set_defaults(func=cmd_setup)

    # start
    p_start = sub.add_parser("start", help="Start ALIE Edge in single, server, or client mode.")
    start_sub = p_start.add_subparsers(dest="start_mode", required=True)

    p_s_single = start_sub.add_parser("single", help="Start local single-machine Edge gateway.")
    p_s_single.add_argument("--config", default=None)
    p_s_single.add_argument("--profile", choices=("online", "offline"), default="offline")
    p_s_single.add_argument("--port", type=int, default=None)
    p_s_single.add_argument("--upstream", default=None)
    p_s_single.add_argument("--context-window", type=int, default=None)
    p_s_single.add_argument("--enable-memory", action="store_true")
    p_s_single.add_argument("--memory-db", default=None)
    p_s_single.add_argument("--workspace", default=None)
    p_s_single.add_argument("--opencode-port", type=int, default=DEFAULT_OPENCODE_PORT)
    p_s_single.add_argument("--run-opencode", action="store_true")
    p_s_single.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    p_s_single.add_argument("--foreground", action="store_true")
    p_s_single.set_defaults(func=cmd_start)

    p_s_server = start_sub.add_parser("server", help="Start authenticated private-network Edge host.")
    p_s_server.add_argument("--config", required=True)
    p_s_server.add_argument("--profile", default=None)
    p_s_server.add_argument("--key-file", default=None)
    p_s_server.add_argument("--upstream-port", type=int, default=11434)
    p_s_server.add_argument("--allow-wildcard", action="store_true")
    p_s_server.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    p_s_server.add_argument("--foreground", action="store_true")
    p_s_server.set_defaults(func=cmd_start)

    p_s_client = start_sub.add_parser("client", help="Launch OpenCode thin laptop client.")
    p_s_client.add_argument("--profile", required=True)
    p_s_client.add_argument("--workspace", default=None)
    p_s_client.add_argument("--port", type=int, default=DEFAULT_OPENCODE_PORT)
    p_s_client.add_argument("--key-file", default=None)
    p_s_client.set_defaults(func=cmd_start)

    # stop
    p_stop = sub.add_parser("stop", help="Stop the owned ALIE Edge PID (strict identity check).")
    p_stop.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    p_stop.add_argument("--timeout", type=int, default=10)
    p_stop.set_defaults(func=cmd_stop)

    # restart
    p_restart = sub.add_parser("restart", help="Stop owned Edge PID and restart from saved metadata.")
    p_restart.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    p_restart.add_argument("--timeout", type=int, default=10)
    p_restart.add_argument("--key-file", default=None)
    p_restart.add_argument("--foreground", action="store_true")
    p_restart.set_defaults(func=cmd_restart)

    # status / health
    for name in ("status", "health"):
        p_st = sub.add_parser(name, help="Probe Edge, Ollama, PID liveness, RAM/VRAM (exits non-zero if unhealthy).")
        p_st.add_argument("--config", default=None)
        p_st.add_argument("--host", default=None)
        p_st.add_argument("--port", type=int, default=None)
        p_st.add_argument("--upstream", default=None)
        p_st.add_argument("--key-file", default=None)
        p_st.add_argument("--project-id", default=None)
        p_st.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
        p_st.add_argument("--timeout", type=float, default=5.0)
        p_st.set_defaults(func=cmd_status)

    # logs
    p_logs = sub.add_parser("logs", help="Tail Edge stdout or stderr log.")
    p_logs.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    p_logs.add_argument("--lines", type=int, default=100)
    p_logs.add_argument("--follow", action="store_true")
    p_logs.add_argument("--stderr", action="store_true")
    p_logs.set_defaults(func=cmd_logs)

    # test
    p_test = sub.add_parser("test", help="Run Edge unit tests, smoke check, or full rehearsal.")
    p_test.add_argument("--mode", choices=("unit", "smoke", "rehearsal"), default="unit")
    p_test.add_argument("--model", default=None)
    p_test.add_argument("--online", action="store_true")
    p_test.add_argument("--parallel-search", action="store_true")
    p_test.add_argument("--context", type=int, default=16384)
    p_test.add_argument("--output", type=int, default=1024)
    p_test.add_argument("--reasoning-profile", choices=("legacy", "qwen4"), default="legacy")
    p_test.set_defaults(func=cmd_test)

    # update
    p_update = sub.add_parser("update", help="Verify clean git tree, reinstall editable package, and run doctor.")
    p_update.add_argument("--extras", default="test,windows")
    p_update.add_argument("--skip-doctor", action="store_true")
    p_update.set_defaults(func=cmd_update)

    # model (local slot + HF GGUF inspect/pull)
    p_model = sub.add_parser("model", help="List Ollama slot, inspect Hugging Face GGUFs, or pull a model.")
    model_sub = p_model.add_subparsers(dest="model_cmd", required=True)

    p_m_list = model_sub.add_parser("list", help="Passively list installed Ollama models and loaded slot.")
    p_m_list.add_argument("--upstream", default=DEFAULT_UPSTREAM)
    p_m_list.set_defaults(func=cmd_model)

    p_m_search = model_sub.add_parser("search", help="Search live Hugging Face Hub models by keyword.")
    p_m_search.add_argument("query", help="Search keywords (e.g. 'muse glimmer').")
    p_m_search.add_argument("--limit", type=int, default=6)
    p_m_search.add_argument("--upstream", default=DEFAULT_UPSTREAM)
    p_m_search.set_defaults(func=cmd_model)

    p_m_insp = model_sub.add_parser("inspect", help="Inspect GGUF files and VRAM fit for a Hugging Face repo URL.")
    p_m_insp.add_argument("url", help="https://huggingface.co/<org>/<repo> or hf.co/<org>/<repo>")
    p_m_insp.add_argument("--upstream", default=DEFAULT_UPSTREAM)
    p_m_insp.set_defaults(func=cmd_model)

    p_m_pull = model_sub.add_parser("pull", help="Stream a Hugging Face GGUF pull into local Ollama.")
    p_m_pull.add_argument("url", help="https://huggingface.co/<org>/<repo> or hf.co/<org>/<repo>[:quant]")
    p_m_pull.add_argument("--quant", default=None, help="Optional quantization tag (e.g. Q4_K_M)")
    p_m_pull.add_argument("--upstream", default=DEFAULT_UPSTREAM)
    p_m_pull.set_defaults(func=cmd_model)

    # bench
    p_bench = sub.add_parser("bench", help="Compare Direct Ollama vs ALIE Edge side-by-side.")
    p_bench.add_argument("--compare", action="store_true", default=True)
    p_bench.add_argument("--model", required=True, help="Exact installed model ID.")
    p_bench.add_argument("--direct", default=DEFAULT_UPSTREAM)
    p_bench.add_argument("--edge", default=f"http://127.0.0.1:{DEFAULT_PORT}/v1")
    p_bench.add_argument("--key-file", default=None)
    p_bench.add_argument("--runs", type=int, default=3)
    p_bench.set_defaults(func=cmd_bench)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
