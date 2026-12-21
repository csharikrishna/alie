"""Unit tests for ``alie.edge.cli`` (mocked; no GPU, network, or real process kills)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import psutil
import pytest

from alie.edge import cli


def _fake_proc(name: str = "python.exe", cmdline: list[str] | None = None, create_time: float = 1000.0):
    proc = MagicMock()
    proc.name.return_value = name
    proc.cmdline.return_value = cmdline if cmdline is not None else ["python.exe", "-m", "alie.edge", "--port", "8000"]
    proc.create_time.return_value = create_time
    return proc


# ---------------------------------------------------------------------------
# Parser & help
# ---------------------------------------------------------------------------


def test_parser_subcommands_present():
    parser = cli.build_parser()
    for argv in (
        ["install"],
        ["doctor"],
        ["setup", "--mode", "single", "--workspace", "."],
        ["start", "single"],
        ["start", "server", "--config", "edge.yaml"],
        ["start", "client", "--profile", "p.json"],
        ["stop"],
        ["restart"],
        ["status"],
        ["health"],
        ["logs"],
        ["test"],
        ["update"],
    ):
        args = parser.parse_args(argv)
        assert args.command in {"install", "doctor", "setup", "start", "stop", "restart", "status", "health", "logs", "test", "update"}


# ---------------------------------------------------------------------------
# check_pid_owned & stop
# ---------------------------------------------------------------------------


def test_check_pid_owned_accepts_matching_process():
    ts = 1_700_000_000.0
    iso = datetime.fromtimestamp(ts + 5, tz=timezone.utc).isoformat()
    with patch.object(cli.psutil, "Process", return_value=_fake_proc("python.exe", ["python", "-m", "alie.edge"], ts)):
        owned, detail = cli.check_pid_owned(1234, {"started_at": iso})
    assert owned is True
    assert detail == "python.exe"


@pytest.mark.parametrize("bad_name", ["ollama.exe", "Ollama", "opencode.exe", "opencode"])
def test_check_pid_owned_refuses_protected_names(bad_name: str):
    with patch.object(cli.psutil, "Process", return_value=_fake_proc(bad_name, ["x", "alie.edge"])):
        owned, detail = cli.check_pid_owned(1234, None)
    assert owned is False
    assert "protected" in detail.lower()


def test_check_pid_owned_refuses_non_edge_cmdline():
    with patch.object(cli.psutil, "Process", return_value=_fake_proc("python.exe", ["python", "-m", "http.server"])):
        owned, detail = cli.check_pid_owned(1234, None)
    assert owned is False
    assert "alie.edge" in detail


def test_check_pid_owned_refuses_empty_cmdline():
    with patch.object(cli.psutil, "Process", return_value=_fake_proc("python.exe", [])):
        owned, detail = cli.check_pid_owned(1234, None)
    assert owned is False
    assert "empty" in detail.lower()


def test_check_pid_owned_refuses_stale_creation_time():
    ts = 1_700_000_000.0
    iso = datetime.fromtimestamp(ts + 120, tz=timezone.utc).isoformat()
    with patch.object(cli.psutil, "Process", return_value=_fake_proc("python.exe", ["python", "-m", "alie.edge"], ts)):
        owned, detail = cli.check_pid_owned(1234, {"started_at": iso})
    assert owned is False
    assert "delta" in detail.lower()


def test_stop_cleans_stale_pid(tmp_path: Path):
    pid_file = tmp_path / "edge.pid"
    meta_file = tmp_path / "edge.meta.json"
    pid_file.write_text("99999\n", encoding="ascii")
    meta_file.write_text("{}\n", encoding="utf-8")
    with patch.object(cli.psutil, "Process", side_effect=psutil.NoSuchProcess(99999)):
        rc = cli.main(["stop", "--state-dir", str(tmp_path)])
    assert rc == 0
    assert not pid_file.exists()
    assert not meta_file.exists()


def test_stop_refuses_unowned_pid_and_keeps_pid_file(tmp_path: Path):
    pid_file = tmp_path / "edge.pid"
    pid_file.write_text("5555\n", encoding="ascii")
    with patch.object(cli.psutil, "Process", return_value=_fake_proc("ollama.exe", ["ollama", "serve"])):
        rc = cli.main(["stop", "--state-dir", str(tmp_path)])
    assert rc == 1
    assert pid_file.exists()


def test_stop_terminates_owned_pid_and_clears_state(tmp_path: Path):
    pid_file = tmp_path / "edge.pid"
    meta_file = tmp_path / "edge.meta.json"
    pid_file.write_text("4321\n", encoding="ascii")
    meta_file.write_text(json.dumps({"pid": 4321}), encoding="utf-8")
    fake = _fake_proc("python.exe", ["python", "-m", "alie.edge"])
    with patch.object(cli.psutil, "Process", return_value=fake):
        rc = cli.main(["stop", "--state-dir", str(tmp_path)])
    assert rc == 0
    fake.terminate.assert_called_once()
    fake.wait.assert_called_once()
    assert not pid_file.exists()
    assert not meta_file.exists()


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------


def _mock_httpx_client(responses: dict[str, tuple[int, str]]):
    class _FakeClient:
        def __init__(self, *args, **kwargs):
            self.seen_headers: list[dict[str, str]] = []

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get(self, url: str, headers=None):
            if headers:
                self.seen_headers.append(dict(headers))
            code, body = responses.get(url, (404, "not found"))
            req = httpx.Request("GET", url)
            return httpx.Response(code, text=body, headers={"content-type": "application/json"}, request=req)

    return _FakeClient


def test_doctor_passes_healthy_single(capsys):
    fake_client = _mock_httpx_client({"http://127.0.0.1:11434/api/tags": (200, '{"models": [{"name": "m1"}]}')})
    with (
        patch.object(cli.shutil, "which", return_value="opencode"),
        patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="1.2.3\n", stderr="")),
        patch.object(cli, "_listening_entries", side_effect=lambda p: [("127.0.0.1", 100)] if p == 11434 else []),
        patch.object(cli.httpx, "Client", fake_client),
    ):
        rc = cli.main(["doctor", "--mode", "single"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "OpenCode v1" in out
    assert "OK" in out


def test_doctor_fails_on_opencode_v2_and_non_loopback_ollama(capsys):
    fake_client = _mock_httpx_client({"http://127.0.0.1:11434/api/tags": (200, '{"models": []}')})
    with (
        patch.object(cli.shutil, "which", return_value="opencode"),
        patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="2.0.1\n", stderr="")),
        patch.object(cli, "_listening_entries", side_effect=lambda p: [("0.0.0.0", 100)] if p == 11434 else []),
        patch.object(cli.httpx, "Client", fake_client),
    ):
        rc = cli.main(["doctor", "--mode", "single"])
    assert rc == 1
    out = capsys.readouterr().out
    assert "FAIL" in out
    assert "0.0.0.0" in out


def test_doctor_server_hides_api_key_value(monkeypatch, capsys):
    secret = "super-secret-value-xyz"
    monkeypatch.setenv("ALIE_EDGE_API_KEY", secret)
    fake_client = _mock_httpx_client({"http://127.0.0.1:11434/api/tags": (200, '{"models": []}')})
    with (
        patch.object(cli.shutil, "which", return_value="opencode"),
        patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="1.1.0\n", stderr="")),
        patch.object(cli, "_listening_entries", side_effect=lambda p: [("127.0.0.1", 100)] if p == 11434 else []),
        patch.object(cli.httpx, "Client", fake_client),
    ):
        rc = cli.main(["doctor", "--mode", "server"])
    assert rc == 0
    out = capsys.readouterr().out
    assert secret not in out
    assert "value hidden" in out


# ---------------------------------------------------------------------------
# status / health
# ---------------------------------------------------------------------------


def test_status_sends_auth_and_project_headers_and_returns_zero(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ALIE_EDGE_API_KEY", "test-key-123")
    captured: list[dict[str, str]] = []

    class _CapturingClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get(self, url: str, headers=None):
            captured.append({"url": url, "headers": dict(headers or {})})
            req = httpx.Request("GET", url)
            return httpx.Response(200, text='{"ok": true}', request=req)

    with (
        patch.object(cli.httpx, "Client", _CapturingClient),
        patch.object(cli, "_gpu_summary", return_value=("OK", "RTX Test")),
        patch.object(cli, "_ram_summary", return_value=("OK", "Free RAM: 16 / 32 GB")),
    ):
        rc = cli.main(["status", "--state-dir", str(tmp_path), "--project-id", "ws-abc"])
    assert rc == 0
    edge_calls = [c for c in captured if "127.0.0.1:8000" in c["url"]]
    assert len(edge_calls) == 3
    for call in edge_calls:
        assert call["headers"].get("Authorization") == "Bearer test-key-123"
        assert call["headers"].get("x-alie-project-id") == "ws-abc"
    tags_call = [c for c in captured if "/api/tags" in c["url"]][0]
    assert "Authorization" not in tags_call["headers"]


def test_health_exits_nonzero_when_endpoint_unhealthy(tmp_path: Path):
    fake_client = _mock_httpx_client({
        "http://127.0.0.1:8000/health": (200, '{"ok": true}'),
        "http://127.0.0.1:8000/ready": (503, '{"ready": false}'),
        "http://127.0.0.1:8000/v1/models": (200, '{"data": []}'),
        "http://127.0.0.1:11434/api/tags": (200, '{"models": []}'),
    })
    with (
        patch.object(cli.httpx, "Client", fake_client),
        patch.object(cli, "_gpu_summary", return_value=("WARN", "n/a")),
        patch.object(cli, "_ram_summary", return_value=("OK", "ok")),
    ):
        rc = cli.main(["health", "--state-dir", str(tmp_path)])
    assert rc == 1


# ---------------------------------------------------------------------------
# install / setup / logs / test / update / restart
# ---------------------------------------------------------------------------


def test_install_uses_constraints_and_creates_venv(tmp_path: Path):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "python-constraints.txt").write_text("", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_run(cmd, cwd=None, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0)

    with (
        patch.object(cli, "_repo_root", return_value=tmp_path),
        patch.object(cli.subprocess, "run", side_effect=fake_run),
    ):
        rc = cli.main(["install", "--extras", "test,windows"])
    assert rc == 0
    assert any("-m" in c and "venv" in c for c in calls)
    pip_call = [c for c in calls if "pip" in c][0]
    assert "-c" in pip_call
    assert ".[test,windows]" in pip_call


def test_setup_server_requires_non_loopback_bind_host(tmp_path: Path):
    rc = cli.main(["setup", "--mode", "server", "--workspace", str(tmp_path), "--bind-host", "127.0.0.1"])
    assert rc == 1


def test_logs_tails_last_n_lines(tmp_path: Path, capsys):
    log = tmp_path / "edge.stdout.log"
    log.write_text("\n".join(f"line {i}" for i in range(1, 11)) + "\n", encoding="utf-8")
    rc = cli.main(["logs", "--state-dir", str(tmp_path), "--lines", "3"])
    assert rc == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["line 8", "line 9", "line 10"]


def test_logs_missing_file_returns_nonzero(tmp_path: Path):
    rc = cli.main(["logs", "--state-dir", str(tmp_path), "--stderr"])
    assert rc == 1


def test_test_smoke_requires_model():
    assert cli.main(["test", "--mode", "smoke"]) == 1


def test_update_refuses_dirty_tree(tmp_path: Path):
    with (
        patch.object(cli, "_repo_root", return_value=tmp_path),
        patch.object(cli.shutil, "which", return_value="git"),
        patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=" M foo.py\n", stderr="")),
    ):
        rc = cli.main(["update"])
    assert rc == 1


def test_restart_replays_saved_metadata(tmp_path: Path):
    meta_file = tmp_path / "edge.meta.json"
    meta_file.write_text(json.dumps({
        "mode": "single",
        "profile": "offline",
        "port": 8123,
        "upstream": "http://127.0.0.1:11434/v1",
    }), encoding="utf-8")
    with (
        patch.object(cli, "cmd_stop", return_value=0) as mock_stop,
        patch.object(cli, "_start_single", return_value=0) as mock_start,
    ):
        rc = cli.main(["restart", "--state-dir", str(tmp_path)])
    assert rc == 0
    mock_stop.assert_called_once()
    mock_start.assert_called_once()
    started_ns = mock_start.call_args.args[0]
    assert started_ns.port == 8123
    assert started_ns.profile == "offline"
