"""Observable fault witnesses for delivery, storage, containment and installation."""
import asyncio
import gzip
import json
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from alie.artifacts import verify_artifacts
from alie.common import ContractError, safe_relative, sha256_file
from alie.lab_service import create_app
from alie.ledger import Ledger
from alie.protocol import SSE
from test_lab import BODY, KEY, PRIVATE, scenario, upstream


async def raw_request(app, send):
    """ASGI transport that can stall the actual downstream response write."""
    body = json.dumps(BODY).encode()
    received = False
    never = asyncio.Event()

    async def receive():
        nonlocal received
        if not received:
            received = True
            return {'type': 'http.request', 'body': body, 'more_body': False}
        await never.wait()

    scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'},
             'http_version': '1.1', 'method': 'POST', 'scheme': 'http',
             'path': '/v1/chat/completions', 'raw_path': b'/v1/chat/completions',
             'query_string': b'', 'root_path': '', 'server': ('test', 80),
             'client': ('127.0.0.1', 12345), 'headers': [
                 (b'authorization', ('Bearer '+KEY).encode()),
                 (b'content-type', b'application/json'),
                 (b'content-length', str(len(body)).encode())]}
    await app(scope, receive, send)


def test_completed_responses_still_consume_admission_slots(tmp_path, upstream):
    async def run(c, l, svc, s):
        app = create_app(svc, KEY)
        release = asyncio.Event()
        tasks = []
        try:
            # Sequential generation finishes, but each response body is blocked.
            for _ in range(8):
                entered = asyncio.Event()
                async def send(message, signal=entered):
                    if message['type'] == 'http.response.body':
                        signal.set()
                        await release.wait()
                tasks.append(asyncio.create_task(raw_request(app, send)))
                await asyncio.wait_for(entered.wait(), 3)
                assert l.status()['owner'] is None
            assert s.calls.count((False, '/v1/chat/completions')) == 8
            r = await c.post('/v1/chat/completions', json=BODY)
            assert r.status_code == 429
            assert s.calls.count((False, '/v1/chat/completions')) == 8
        finally:
            release.set()
            await asyncio.gather(*tasks, return_exceptions=True)
        assert svc.readers == 0 and s.abort == 0
        assert (await c.post('/v1/chat/completions', json=BODY)).status_code == 200
    scenario(tmp_path, upstream, run)


def test_downstream_write_deadline_releases_only_http_capacity(tmp_path, upstream, monkeypatch):
    from alie import lab_service
    monkeypatch.setattr(lab_service, 'CLIENT_SEND_TIMEOUT', .1, raising=False)
    async def run(c, l, svc, s):
        async def send(message):
            if message['type'] == 'http.response.body':
                await asyncio.sleep(.5)
        # Generation already finished and native idle was proven. A delivery
        # timeout must not quarantine unrelated future generations.
        with pytest.raises(TimeoutError):
            await raw_request(create_app(svc, KEY), send)
        assert svc.readers == 0 and l.status()['owner'] is None
        assert l.status()['state'] == 'READY' and s.abort == 0
        assert (await c.post('/v1/chat/completions', json=BODY)).status_code == 200
    scenario(tmp_path, upstream, run)


def test_watchdog_containment_begins_before_cancellation_resistant_io_stops(tmp_path, upstream):
    async def run(c, l, svc, s):
        entered, cancelled, release = (asyncio.Event() for _ in range(3))
        async def slow(body):
            entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                await release.wait()
                raise
        svc.runtime.prepare = slow
        svc.deadline = .2
        async def emit(_): pass
        task = asyncio.create_task(svc.execute(BODY, emit))
        try:
            await asyncio.wait_for(entered.wait(), 1)
            await asyncio.wait_for(cancelled.wait(), 1)
            # The native operation is still unwinding. Containment and health
            # cannot depend on it returning from cancellation first.
            for _ in range(40):
                if s.abort: break
                await asyncio.sleep(.01)
            assert svc.faulted and s.abort == 1 and not task.done()
            assert (await c.get('/health')).status_code == 503
            assert (await c.post('/v1/chat/completions', json=BODY)).status_code == 503
        finally:
            release.set()
            await asyncio.gather(task, return_exceptions=True)
        assert l.status()['owner'] and l.status()['state'] == 'QUARANTINED'
    scenario(tmp_path, upstream, run)


def test_verified_artifact_cannot_be_an_internal_symbolic_link(tmp_path):
    root = tmp_path/'artifacts'; root.mkdir()
    original = root/'original.bin'; original.write_bytes(b'valid fixture')
    alias = root/'alias.bin'
    try:
        alias.symlink_to(original)
    except (OSError, NotImplementedError):
        pytest.skip('host cannot create symlinks')
    entry = {'path': 'alias.bin', 'bytes': original.stat().st_size, 'sha256': sha256_file(original)}
    with pytest.raises(ContractError):
        verify_artifacts(root, [entry])
    # Same bytes at a regular, named path remain usable.
    assert verify_artifacts(root, [dict(entry, path='original.bin')]) == [original]


@pytest.mark.parametrize('name', ['CONIN$.txt', 'CONOUT$', 'NUL .txt', 'COM1 .dll'])
def test_windows_device_aliases_are_not_artifact_paths(tmp_path, name):
    with pytest.raises(ContractError):
        safe_relative(tmp_path, name)


def test_interrupted_bootstrap_blocks_previous_install_receipt(tmp_path):
    from alie.install import launch_worker, report_write
    report_write(tmp_path/'install.json', {'status': 'installed_unqualified'})
    (tmp_path/'bootstrap.pending').write_text('interrupted dependency update')
    with pytest.raises(ContractError, match='setup did not finish'):
        launch_worker(tmp_path, tmp_path/'peaks.json')


def test_queue_queries_do_not_scan_terminal_history(tmp_path):
    l = Ledger(tmp_path/'state.db')
    with l.tx() as db:
        db.executemany("INSERT INTO requests VALUES(?,0,?,1,0,'SUCCEEDED','succeeded')",
                       ((str(i), 'a'*64) for i in range(10000)))
        db.execute("INSERT INTO requests VALUES('queued',0,?,1,10,'QUEUED',NULL)", ('a'*64,))
    with l.read() as db:
        order = db.execute("EXPLAIN QUERY PLAN SELECT * FROM requests WHERE state='QUEUED' ORDER BY rowid LIMIT 1").fetchall()
        expiry = db.execute("EXPLAIN QUERY PLAN UPDATE requests SET state='FAILED',outcome='queue_timeout' WHERE state='QUEUED' AND expires<=?", (11,)).fetchall()
        assert any('queued_order' in r['detail'] for r in order)
        assert any('queued_order' in r['detail'] for r in expiry)
        assert db.execute("SELECT id FROM requests WHERE state='QUEUED' ORDER BY rowid LIMIT 1").fetchone()[0] == 'queued'


def test_encoded_upstream_response_rejected_before_decode():
    from alie.lab_runtime import SwapRuntime
    seen = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self):
            seen.append(self.headers.get('Accept-Encoding'))
            compressed = gzip.compress(b'{"status":"ok"}')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Encoding', 'gzip')
            self.send_header('Content-Length', str(len(compressed)))
            self.end_headers()
            self.wfile.write(compressed)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    async def run():
        port = server.server_port
        rt = SwapRuntime(port, 8091 if port != 8091 else 8092, PRIVATE, lambda _: True)
        try:
            with pytest.raises(ContractError, match='encoded upstream'):
                await rt._json(rt.swap, 'GET', '/health', port=port)
            assert seen == ['identity']
        finally:
            await rt.close()
    try: asyncio.run(run())
    finally: server.shutdown(); server.server_close()


def test_sse_comment_flood_has_complexity_bound():
    parser = SSE()
    with pytest.raises(ContractError, match='line count'):
        parser.feed(b':\n\n'*32769)
    # Ordinary fragmented SSE continues to work.
    good = SSE()
    assert good.feed(b'data: ok\n') == []
    assert good.feed(b'\n') == ['ok']
    good.finish()
