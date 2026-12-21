"""One-machine, authenticated split-workstation acceptance runner.

Only launches its own Edge and optional OpenCode processes. Inference remains
operator-owned; no downloads, context repair, firewall or existing config edits.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any

import httpx
import psutil
import yaml

from .config import EdgeConfig, ENV_GATEWAY_API_KEY, ENV_UPSTREAM_API_KEY, split_workstation_settings
from .proxy import check_runtime_context
from .setup import build_profile
from .rehearsal_checks import (RehearsalError, acceptance, client_read_test, native_residency, require,
                               validate_effective_config, verify_client_gateway_flow)


def prepare_run(state: Path, *, model: str, backend: str, upstream_port: int,
                edge_port: int, context: int, output: int, online: bool,
                parallel_search: bool, reasoning_profile: str) -> tuple[EdgeConfig, dict, Path]:
    """Create an independent reproducible sandbox and env-only credential."""
    require(not parallel_search or online, "--parallel-search requires --online")
    require(bool(model.strip()) and 128 <= output <= 8192 and output + 512 < context,
            "Use an exact model ID and an output budget of 128..8192 that fits the context.")
    require(1 <= edge_port <= 65535 and 1 <= upstream_port <= 65535 and edge_port != upstream_port,
            "Edge and upstream ports must be different valid TCP ports")
    state.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="run-", dir=state))
    workspace = run / "workspace"
    workspace.mkdir()
    (workspace / "calculator.py").write_text(
        "def add(a, b):\n    return a + b\n\nif __name__ == '__main__':\n    assert add(2, 3) == 5\n    print('READY')\n",
        encoding="utf-8",
    )
    (workspace / "AGENTS.md").write_text(
        "This is an isolated acceptance workspace. Read before editing. Ask before writes and shell commands. "
        "Do not access files outside this workspace or disclose keys.\n", encoding="utf-8")
    cfg = EdgeConfig(
        host="127.0.0.1", port=edge_port,
        upstream_base_url=f"http://127.0.0.1:{upstream_port}/v1",
        upstream_kind=backend, runtime_model=model, reasoning_profile=reasoning_profile,
        gateway_api_key=secrets.token_urlsafe(32), upstream_api_key=os.environ.get(ENV_UPSTREAM_API_KEY),
        context_window=context, default_output_tokens=output,
        offline_mode=not online, enable_web_rag=online, parallel_search=parallel_search,
        metrics_log_path=str(run / "metrics.jsonl"),
        **split_workstation_settings("rehearsal-" + secrets.token_hex(12), str(run / "memory.sqlite"), fast_research=True),
    )
    profile = build_profile(cfg, model, auth=True, lean_agent=True)
    # No actual credential is ever written to either generated profile.
    config_data = {k: v for k, v in asdict(cfg).items() if k not in ("gateway_api_key", "upstream_api_key")}
    (run / "edge.yaml").write_text(yaml.safe_dump(config_data, sort_keys=False), encoding="utf-8")
    (run / "opencode.json").write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    return cfg, profile, run


def verify_listeners(upstream_port: int, edge_port: int, web_port: int | None) -> None:
    """Passive, fail-closed listener check; never stop a process by port/PID."""
    ports = [upstream_port, edge_port] + ([web_port] if web_port is not None else [])
    require(len(set(ports)) == len(ports) and all(1 <= p <= 65535 for p in ports),
            "Upstream, Edge and OpenCode must have distinct valid ports")
    listeners = [entry for entry in psutil.net_connections(kind="tcp")
                 if entry.status == psutil.CONN_LISTEN and entry.laddr]
    upstream = [entry.laddr.ip for entry in listeners if entry.laddr.port == upstream_port]
    require("127.0.0.1" in upstream and all(addr in ("127.0.0.1", "::1") for addr in upstream),
            "Start the intended inference runtime on 127.0.0.1 only; do not expose Ollama/llama.cpp.")
    require(not any(entry.laddr.port in ports[1:] for entry in listeners),
            "A rehearsal port is already listening. Choose unused ports; existing processes are untouched.")


def gateway_env(config: EdgeConfig) -> dict[str, str]:
    return {**os.environ, ENV_GATEWAY_API_KEY: config.gateway_api_key}


def client_env(config: EdgeConfig, profile: dict, run: Path, ui_password: str) -> dict[str, str]:
    # Drop inherited OpenCode overrides and upstream credentials. XDG roots are
    # isolated from daily OpenCode sessions and their global config/auth files.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("OPENCODE_", "GIT_", "AWS_"))
           and not k.upper().endswith(("_API_KEY", "_TOKEN"))
           and k.upper() not in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")}
    for kind in ("CONFIG", "DATA", "STATE", "CACHE"):
        directory = run / "client" / kind.lower()
        directory.mkdir(parents=True, exist_ok=True)
        env[f"XDG_{kind}_HOME"] = str(directory)
    config_dir = run / "client" / "config" / "opencode"
    config_dir.mkdir(parents=True, exist_ok=True)
    env.update({
        ENV_GATEWAY_API_KEY: config.gateway_api_key,
        "OPENCODE_CONFIG_CONTENT": json.dumps(profile),
        "OPENCODE_CONFIG_DIR": str(config_dir),
        "OPENCODE_DISABLE_PROJECT_CONFIG": "true",
        "OPENCODE_DISABLE_AUTOUPDATE": "true",
        "OPENCODE_DISABLE_MODELS_FETCH": "true",
        "OPENCODE_PURE": "true",
        "OPENCODE_SERVER_USERNAME": "opencode",
        "OPENCODE_SERVER_PASSWORD": ui_password,
        "NO_PROXY": "127.0.0.1,localhost",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(run / "git-empty-config"),
    })
    return env



def init_workspace(run: Path) -> None:
    """Create only a local fixture baseline, with no external Git config/hooks."""
    git = shutil.which("git")
    require(bool(git), "Git is required for OpenCode diff acceptance; install Git or use --smoke-only.")
    workspace = run / "workspace"
    empty = run / "git-empty"
    empty.mkdir()
    config = run / "git-empty-config"
    config.touch(exist_ok=False)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(config)})
    for command in (["init", "--quiet", "--template", str(empty)],
                    ["add", "--", "calculator.py", "AGENTS.md"],
                    ["-c", "user.name=ALIE Rehearsal", "-c", "user.email=rehearsal@localhost",
                     "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={empty}", "commit", "--quiet", "-m", "Fixture baseline"]):
        subprocess.run([git, *command], cwd=workspace, env=env, check=True,
                       capture_output=True, timeout=15)


def spawn(args: list[str], *, cwd: Path, env: dict, log: Any = None) -> subprocess.Popen:
    # No shell interpretation of model names, paths or ports.
    group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
             else {"start_new_session": True})
    return subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            stdout=log, stderr=subprocess.STDOUT if log is not None else None, **group)


def stop_owned(child: subprocess.Popen | None) -> None:
    if child is None or child.poll() is not None:
        return
    try:
        child.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
        child.wait(timeout=12)
        return
    except (OSError, subprocess.TimeoutExpired):
        pass
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)


def wait_http(child: subprocess.Popen, client: httpx.Client, url: str,
              *, headers: dict | None = None, auth: tuple | None = None, timeout: float = 45) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        require(child.poll() is None, "A rehearsal child exited before readiness. See its log/console.")
        try:
            reply = client.get(url, headers=headers, auth=auth, timeout=3)
            if reply.status_code == 200:
                data = reply.json()
                require(isinstance(data, dict), "Readiness payload is not a JSON object.")
                return data
            if reply.status_code == 503:
                data = reply.json()
                gov = data.get("governor", {})
                if gov.get("pressure") == "critical":
                    raise RehearsalError("Resource governor reports critical pressure; cool/free memory before retrying.")
                if data.get("context_mismatch"):
                    raise RehearsalError("Resident model context is smaller than selected profile.")
            elif reply.status_code in (401, 403):
                raise RehearsalError("Rehearsal authentication or scope failed.")
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.25)
    raise RehearsalError("Readiness timed out; inspect the child log, runtime context and resource pressure.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="Exact existing installed local model ID")
    parser.add_argument("--backend", choices=("ollama", "llamacpp"), default="ollama")
    parser.add_argument("--upstream-port", type=int)
    parser.add_argument("--edge-port", type=int, default=8001)
    parser.add_argument("--web-port", type=int, default=4097)
    parser.add_argument("--context", type=int, default=16384, choices=(8192, 16384, 32768, 65536))
    parser.add_argument("--output", type=int, default=1024)
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--parallel-search", action="store_true")
    parser.add_argument("--reasoning-profile", choices=("legacy", "qwen4"), default="legacy")
    parser.add_argument("--smoke-only", action="store_true", help="Run live API acceptance and exit without OpenCode.")
    parser.add_argument("--opencode-exe", help="Native OpenCode v1 executable (not npm .cmd/.ps1 shim).")
    parser.add_argument("--benchmark-runs", type=int, choices=range(0, 6), default=0)
    parser.add_argument("--state-dir", type=Path, default=Path.home() / ".alie" / "rehearsals")
    args = parser.parse_args()
    edge = web = None
    run = None
    report: dict[str, Any] = {"kind": "live_same_machine_acceptance", "result": "in_progress", "checks": []}
    def persist() -> None:
        if run is not None:
            partial = run / "acceptance.json.tmp"
            partial.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            partial.replace(run / "acceptance.json")
    def record(name: str, details: dict) -> None:
        report["checks"].append({"name": name, **details})
        persist()
        print(f"Completed: {name}", flush=True)
    try:
        upstream_port = args.upstream_port if args.upstream_port is not None else (11434 if args.backend == "ollama" else 8080)
        verify_listeners(upstream_port, args.edge_port, None if args.smoke_only else args.web_port)
        exe = None
        if not args.smoke_only:
            exe = shutil.which(args.opencode_exe or ("opencode.exe" if os.name == "nt" else "opencode"))
            require(bool(exe) and (os.name != "nt" or Path(exe).suffix.lower() == ".exe"),
                    "OpenCode native v1 binary not found; supply --opencode-exe or use --smoke-only first.")
        cfg, profile, run = prepare_run(args.state_dir.resolve(), model=args.model, backend=args.backend,
            upstream_port=upstream_port, edge_port=args.edge_port, context=args.context, output=args.output,
            online=args.online, parallel_search=args.parallel_search, reasoning_profile=args.reasoning_profile)
        report.update({"model": args.model, "backend": args.backend, "context": args.context, "output": args.output,
                       "online": args.online, "edge_port": args.edge_port, "web_port": args.web_port})
        print(f"Isolated run: {run}", flush=True)
        try:
            check_runtime_context(cfg, args.model)
        except (ValueError, httpx.HTTPError) as exc:
            raise RehearsalError("Read-only model/context preflight failed. Verify the installed model and explicit num_ctx/native /props; no model was changed.") from exc
        with (run / "edge.log").open("xb") as log:
            edge = spawn([sys.executable, "-m", "alie.edge", "--config", str(run / "edge.yaml")],
                         cwd=Path(__file__).resolve().parents[2], env=gateway_env(cfg), log=log)
            with httpx.Client(timeout=300, trust_env=False, follow_redirects=False) as client:
                headers = {"Authorization": f"Bearer {cfg.gateway_api_key}", "x-alie-project-id": cfg.default_project_id}
                base = f"http://127.0.0.1:{cfg.port}"
                require(wait_http(edge, client, base + "/ready", headers=headers).get("ready") is True, "Edge not ready.")
                acceptance(client, cfg, record, online=args.online, benchmark_runs=args.benchmark_runs)
                record("native_residency", native_residency(client, cfg))
                report["result"] = "api_pass_client_not_tested"
                if not args.smoke_only:
                    init_workspace(run)
                    ui_password = secrets.token_urlsafe(18)
                    env = client_env(cfg, profile, run, ui_password)
                    version = subprocess.run([exe, "--version"], env=env, cwd=run / "workspace",
                                             capture_output=True, text=True, timeout=20, check=True).stdout.strip()
                    require(bool(re.search(r"\b1\.\d+\.\d+\b", version)), "Use OpenCode v1 for this rehearsal, not v2.")
                    web = spawn([exe, "web", "--hostname", "127.0.0.1", "--port", str(args.web_port)],
                                cwd=run / "workspace", env=env)
                    web_base = f"http://127.0.0.1:{args.web_port}"
                    auth = ("opencode", ui_password)
                    health = wait_http(web, client, web_base + "/global/health", auth=auth, timeout=90)
                    require(client.get(web_base + "/config", timeout=5).status_code == 401, "OpenCode local UI password was not enforced.")
                    require(health.get("healthy") is True, "OpenCode health failed.")
                    effective = client.get(web_base + "/config", auth=auth, timeout=30)
                    require(effective.status_code == 200, "Could not read effective OpenCode v1 configuration.")
                    validate_effective_config(effective.json(), profile)
                    record("opencode_health_and_config", {"status": "pass", "version": health.get("version")})
                    print("Testing one read-only agent turn (cold prefill can take time); do not approve other tools.", flush=True)
                    witness = client_read_test(client, web_base, auth, cfg, run / "workspace")
                    record("opencode_live_read", witness)
                    record("opencode_gateway_flow", verify_client_gateway_flow(run / "metrics.jsonl", cfg, witness["session_id"]))
                    report["result"] = "api_and_client_read_pass_manual_ui_pending"
                    persist()
                    print(f"OpenCode Web: {web_base} (user opencode; temporary UI password: {ui_password})", flush=True)
                    print("Complete the manual UI checklist in SAME_MACHINE_REHEARSAL.md. Ctrl+C stops only rehearsal processes.", flush=True)
                    while edge.poll() is None and web.poll() is None:
                        time.sleep(0.5)
                    raise RehearsalError("A rehearsal process exited. Inspect its logs before retrying.")
                return 0
    except KeyboardInterrupt:
        if report["result"] == "in_progress" or (not args.smoke_only and report["result"] == "api_pass_client_not_tested"):
            report["result"] = "interrupted_before_acceptance"
            return 130
        return 0
    except (RehearsalError, ValueError, OSError, KeyError, TypeError, AttributeError, IndexError,
            httpx.HTTPError, psutil.Error, subprocess.SubprocessError) as exc:
        report["result"] = "failed"
        report["failure"] = str(exc) if isinstance(exc, RehearsalError) else type(exc).__name__
        print(f"Rehearsal failed: {report['failure']}", file=sys.stderr, flush=True)
        return 1
    finally:
        try:
            stop_owned(web)
        finally:
            stop_owned(edge)
        if run is not None:
            persist()
            print(f"Acceptance evidence: {run / 'acceptance.json'}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
