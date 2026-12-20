import asyncio
import copy
import json
import time

import httpx
import pytest

from alie.common import ContractError
from alie.governor import RESERVE
from alie.lab_monitor import Watchdog
from alie.lab_runtime import SwapRuntime
from alie.lab_service import LabService, create_app
from alie.ledger import Ledger
from alie.requests import normalize_body, walk_schema
from alie.zcode_compat import (
    ClientToolConfig,
    ContextBudgetError,
    ModelCapability,
    PermissionPolicy,
    QwenToolTagFilter,
    ZCodeCompatConfig,
    adapt_request,
    adapt_schema_for_model,
    budget_context,
    filter_completion_message,
    is_loopback_host,
    redact_headers_for_log,
    select_tools,
    validate_authoritative_schema,
    validate_tool_arguments,
)
from test_lab import KEY, PRIVATE, upstream  # noqa: F401
from test_m2 import profile


def _tool(name: str, desc: str = 'Tool', params: dict | None = None, **extra) -> dict:
    return {
        'type': 'function',
        'function': {
            'name': name,
            'description': desc,
            'parameters': params or {'type': 'object', 'properties': {'path': {'type': 'string'}}, 'required': ['path']},
        },
        **extra,
    }


def _light_profile():
    from alie.profiles import Profile
    from alie.hardware_profiles import light_hash
    return Profile.parse({
        'schema': 1,
        'alias': 'local-worker',
        'model_hash': light_hash(),
        'runtime_hash': 'b' * 64,
        'host_hash': 'c' * 64,
        'config_hash': 'd' * 64,
        'context': 4096,
        'output': 512,
        'peaks': {p: {'ram': 1, 'vram': 1, 'commit': 1, 'wddm': 1} for p in ('cold', 'warm', 'decode')},
    })


# ---------------------------------------------------------------------------
# Phase 1.4: Gateway, Loopback, No API Key Logging, Request Normalization
# ---------------------------------------------------------------------------

def test_loopback_and_header_redaction():
    assert is_loopback_host('127.0.0.1')
    assert is_loopback_host('::1')
    assert is_loopback_host('localhost')
    assert not is_loopback_host('0.0.0.0')
    assert not is_loopback_host('192.168.1.50')

    redacted = redact_headers_for_log({
        'Authorization': 'Bearer super-secret-key',
        'X-API-Key': 'secret-2',
        'Content-Type': 'application/json',
    })
    assert redacted['authorization'] == '[REDACTED]'
    assert redacted['x-api-key'] == '[REDACTED]'
    assert redacted['content-type'] == 'application/json'
    assert 'super-secret-key' not in json.dumps(redacted)


def test_adapt_request_normalizes_zcode_payload():
    p = profile()
    raw = {
        'model': p.alias,
        'messages': [
            {'role': 'developer', 'content': [{'type': 'text', 'text': 'Follow repo rules.'}]},
            {'role': 'user', 'content': [{'type': 'text', 'text': 'Read main.py'}]},
        ],
        'max_tokens': 99999,
        'max_completion_tokens': 1024,
        'parallel_tool_calls': True,
        'metadata': {'session': 'zcode-1'},
        'tools': [_tool('Read')],
    }
    adapted, stats = adapt_request(raw, p)
    norm = normalize_body(adapted, p)
    assert norm['messages'][0] == {'role': 'system', 'content': 'Follow repo rules.'}
    assert norm['messages'][1] == {'role': 'user', 'content': 'Read main.py'}
    assert norm['max_tokens'] == 1024
    assert norm['parallel_tool_calls'] is False
    assert 'metadata' not in norm
    assert stats['kept_names'] == ['Read']


# ---------------------------------------------------------------------------
# Phase 1.5: Intelligent Context-Aware Tool Selection
# ---------------------------------------------------------------------------

def test_tool_selection_compat4_vs_expanded_and_permissions():
    tools = [
        _tool('Read', 'Read a file'),
        _tool('Edit', 'Edit a file'),
        _tool('Write', 'Write a file'),
        _tool('Bash', 'Run shell command'),
        _tool('Grep', 'Search code with regex'),
        _tool('Glob', 'Find files by pattern'),
        _tool('WebFetch', 'Fetch remote URL', **{'x-alie-requires-approval': True}),
    ]
    msgs = [{'role': 'user', 'content': 'Please grep and glob for auth handlers in the codebase'}]

    # Constrained 4K profile -> compat_4 mode
    light = _light_profile()
    res_light = select_tools(tools, msgs, light)
    assert res_light.mode == 'compat_4'
    assert res_light.kept_names == ['Read', 'Edit', 'Write', 'Bash']

    # Qualified 8K profile -> expanded mode includes Grep & Glob, excludes unapproved WebFetch
    p = profile()
    res_exp = select_tools(tools, msgs, p)
    assert res_exp.mode == 'expanded'
    assert 'Grep' in res_exp.kept_names and 'Glob' in res_exp.kept_names
    assert 'WebFetch' not in res_exp.kept_names
    assert res_exp.dropped_reasons['WebFetch'] == 'unapproved_elevated_permission'

    # Explicit tool_choice for unapproved tool must fail closed
    with pytest.raises(ContractError, match='tool_choice_not_permitted'):
        select_tools(
            tools,
            msgs,
            p,
            permissions=PermissionPolicy(denied_tools=frozenset({'Bash'})),
            tool_choice={'type': 'function', 'function': {'name': 'Bash'}},
        )


# ---------------------------------------------------------------------------
# Phase 1.6: Safe Tool-Schema Adaptation & Authoritative Validation
# ---------------------------------------------------------------------------

def test_schema_adaptation_and_authoritative_validation():
    rich_schema = {
        '$schema': 'https://json-schema.org/draft/2020-12/schema',
        'type': 'object',
        'allOf': [
            {'required': ['path']},
        ],
        'properties': {
            'path': {'type': 'string', 'pattern': r'^[a-z0-9_/.-]+$', 'format': 'uri-reference'},
            'mode': {'anyOf': [{'type': 'string', 'enum': ['fast', 'full']}, {'type': 'null'}]},
            'nested': {
                'type': 'object',
                'properties': {'limit': {'type': 'integer', 'minimum': 1}},
                'additionalProperties': False,
            },
        },
        'propertyNames': {'pattern': '^[a-zA-Z_]+$'},
        'additionalProperties': False,
        'if': {'properties': {'mode': {'const': 'full'}}},
        'then': {'required': ['nested']},
    }
    auth = validate_authoritative_schema(rich_schema)
    adaptations = []
    model_schema = adapt_schema_for_model(auth, adaptations=adaptations)
    # Model-facing schema must satisfy ALIE's strict walk_schema
    walk_schema(model_schema)
    assert '$schema' not in model_schema
    assert 'if' not in model_schema and 'pattern' not in model_schema['properties']['path']

    # Authoritative validation still enforces original pattern & conditional constraints
    schemas = {'Read': auth}
    assert validate_tool_arguments('Read', {'path': 'src/app.py', 'mode': 'fast'}, schemas)['path'] == 'src/app.py'
    with pytest.raises(ContractError, match='invalid tool arguments'):
        validate_tool_arguments('Read', {'path': '../BAD PATH!', 'mode': 'fast'}, schemas)
    with pytest.raises(ContractError, match='invalid tool arguments'):
        validate_tool_arguments('Read', {'path': 'src/app.py', 'mode': 'full'}, schemas)  # missing 'nested' per if/then


def test_schema_rejects_refs_and_unsafe_regex():
    with pytest.raises(ContractError, match='references'):
        validate_authoritative_schema({'type': 'object', 'properties': {'x': {'$ref': 'https://evil.invalid/a'}}})
    with pytest.raises(ContractError, match='unsafe or invalid schema pattern'):
        validate_authoritative_schema({'type': 'object', 'properties': {'x': {'type': 'string', 'pattern': '(a+)+'}}})


# ---------------------------------------------------------------------------
# Phase 1.7: Native-Token-Aware Structured Context Budgeting
# ---------------------------------------------------------------------------

def test_structured_context_budgeting_and_reconstruction():
    p = _light_profile()  # 4096 ctx
    msgs = [
        {'role': 'system', 'content': 'Core system instruction.'},
        {'role': 'system', 'x_alie_category': 'governed_constraints', 'content': 'GOVERNED: never bypass safety.'},
        {'role': 'developer', 'content': 'Developer policy.'},
        {'role': 'assistant', 'x_alie_category': 'memory', 'content': 'Old memory ' * 800},
        {'role': 'user', 'content': 'Old question ' * 600},
        {'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'tc1', 'type': 'function', 'function': {'name': 'Read', 'arguments': '{"path":"a.py"}'}}]},
        {'role': 'tool', 'tool_call_id': 'tc1', 'content': 'Tool output ' * 600},
        {'role': 'user', 'content': 'Current question: summarize status.'},
    ]
    out_msgs, _, report = budget_context(msgs, [_tool('Read')], p, output_reserve=256, allow_reconstruction=True)
    assert report['fits'] is True
    assert any(r['category'] == 'memory' and r['action'] == 'evicted' for r in report['reconstructions'])
    contents = [m.get('content') or '' for m in out_msgs]
    assert any('GOVERNED: never bypass safety.' in c for c in contents)
    assert any('Current question: summarize status.' in c for c in contents)

    # Disabling reconstruction raises structured ContextBudgetError
    with pytest.raises(ContextBudgetError) as exc_info:
        budget_context(msgs, [_tool('Read')], p, output_reserve=256, allow_reconstruction=False)
    assert exc_info.value.report['fits'] is False

    # Native token_counter is respected when supplied
    _, _, native_report = budget_context(
        [{'role': 'user', 'content': 'hi'}],
        [],
        p,
        output_reserve=64,
        token_counter=lambda payload: 42,
    )
    assert native_report['token_source'] == 'native'
    assert native_report['total_input_tokens'] == 42


# ---------------------------------------------------------------------------
# Phase 1.8: Narrowly Scoped Qwen <tools> Compatibility
# ---------------------------------------------------------------------------

def test_qwen_tool_tag_filter_preserves_code_and_chunks():
    schemas = {'Read': validate_authoritative_schema({'type': 'object', 'properties': {'path': {'type': 'string'}}, 'required': ['path']})}
    sample = (
        'Here is an example:\n```xml\n<tools>{"name":"Read","arguments":{"path":"x"}}</tools>\n```\n'
        'Inline `<tools>keep</tools>` stays.\n'
        '<tools>{"name":"Read","arguments":{"path":"src/main.py"}}</tools>\n'
        '<tools>arbitrary unapproved text</tools>\nDone.'
    )
    flt = QwenToolTagFilter(schemas, allow_structured_extraction=True, strip_invalid=True)
    # Feed 2 characters at a time to stress chunk boundaries
    emitted = ''.join(flt.feed(sample[i:i + 2]) for i in range(0, len(sample), 2)) + flt.flush()

    assert '```xml\n<tools>{"name":"Read","arguments":{"path":"x"}}</tools>\n```' in emitted
    assert 'Inline `<tools>keep</tools>` stays.' in emitted
    assert 'arbitrary unapproved text' not in emitted
    assert 'Done.' in emitted
    assert len(flt.extracted_calls) == 1
    assert flt.extracted_calls[0]['id'].startswith('call_qwen_1_')
    assert flt.extracted_calls[0]['function']['name'] == 'Read'

    # Never auto-authorize invalid arguments or unknown tools
    flt2 = QwenToolTagFilter(schemas, allow_structured_extraction=True, strip_invalid=True)
    out2 = flt2.feed('<tools>{"name":"Bash","arguments":{"cmd":"rm -rf /"}}</tools>') + flt2.flush()
    assert out2 == ''
    assert flt2.extracted_calls == []

    # Cancellation clears partial tag state
    flt3 = QwenToolTagFilter(schemas, allow_structured_extraction=True)
    flt3.feed('Hello <tools>{"name":"Read"')
    flt3.cancel()
    assert flt3.flush() == ''
    assert flt3.extracted_calls == []

    # ZCODE-003: double-backtick inline code & unclosed backtick bounded to single paragraph
    flt4 = QwenToolTagFilter(schemas, allow_structured_extraction=False, strip_invalid=True)
    s4 = 'Use ``<tools>keep`in</tools>`` here.\n\nUnclosed `tick\n\n<tools>strip me</tools>End.'
    out4 = ''.join(flt4.feed(s4[i:i + 2]) for i in range(0, len(s4), 2)) + flt4.flush()
    assert '``<tools>keep`in</tools>``' in out4
    assert 'strip me' not in out4
    assert 'End.' in out4


# ---------------------------------------------------------------------------
# End-to-End Gateway Integration (Phase 1.4-1.8 over /v1/chat/completions)
# ---------------------------------------------------------------------------

def test_gateway_zcode_compat_end_to_end(tmp_path, upstream):  # noqa: F811
    state, ports = upstream

    async def run():
        p = profile()
        ledger = Ledger(tmp_path / 'state.db')
        ledger.recover(quiescent=True)
        ledger.stage(p.id)
        ledger.finish_activation(smoke_pass=True, quiescent=True)
        runtime = SwapRuntime(*ports, PRIVATE, lambda port: port in ports)

        def sample():
            return dict(t=time.monotonic(), **{k: v + 3 * 1024**3 for k, v in RESERVE.items()})

        svc = LabService(p, ledger, runtime, Watchdog(sample, interval=0.03), lambda: True, deadline=3)
        rich_read = _tool(
            'Read',
            'Read file',
            {
                '$schema': 'https://json-schema.org/draft/2020-12/schema',
                'type': 'object',
                'properties': {'path': {'type': 'string', 'pattern': r'^[a-z0-9_./-]+$'}},
                'required': ['path'],
                'additionalProperties': False,
            },
        )
        cfg = ZCodeCompatConfig(allow_structured_tool_tags=False, strip_invalid_tool_tags=True)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=create_app(svc, KEY, client_compat=cfg)),
                base_url='http://127.0.0.1:8090',
                headers={'Authorization': 'Bearer ' + KEY},
            ) as cli:
                # 1. Non-streaming with developer role, rich schema, extra metadata, Qwen <tools> noise
                state.reply = lambda b, base: ({'role': 'assistant', 'content': 'Answer\n<tools>noise</tools>'}, 'stop')
                r = await cli.post('/v1/chat/completions', json={
                    'model': 'local-worker',
                    'messages': [{'role': 'developer', 'content': [{'type': 'text', 'text': 'Be concise'}]}, {'role': 'user', 'content': 'Hi'}],
                    'tools': [rich_read],
                    'parallel_tool_calls': True,
                    'metadata': {'client': 'zcode'},
                })
                assert r.status_code == 200
                assert r.json()['choices'][0]['message']['content'] == 'Answer\n'

                # 2. Authoritative schema validation rejects upstream tool_call violating pattern
                state.reply = lambda b, base: ({
                    'role': 'assistant',
                    'content': None,
                    'tool_calls': [{'id': 'c1', 'type': 'function', 'function': {'name': 'Read', 'arguments': '{"path":"BAD PATH!"}'}}],
                }, 'tool_calls')
                r2 = await cli.post('/v1/chat/completions', json={
                    'model': 'local-worker',
                    'messages': [{'role': 'user', 'content': 'Read file'}],
                    'tools': [rich_read],
                })
                assert r2.status_code == 400

                # 3. Streaming SSE preserves legitimate text and strips <tools> noise
                r3 = await cli.post('/v1/chat/completions', json={
                    'model': 'local-worker',
                    'messages': [{'role': 'user', 'content': 'Hi'}],
                    'stream': True,
                })
                assert r3.status_code == 200
                assert 'OK' in r3.text and '[DONE]' in r3.text

                # 4. ZCODE-004: duplicate X-ALIE-Client header rejected with 400
                r4 = await cli.post(
                    '/v1/chat/completions',
                    json={'model': 'local-worker', 'messages': [{'role': 'user', 'content': 'Hi'}]},
                    headers=[('X-ALIE-Client', 'zcode'), ('X-ALIE-Client', 'zcode')],
                )
                assert r4.status_code == 400
        finally:
            await runtime.close()

    asyncio.run(run())


def test_cli_client_compat_wiring(monkeypatch, tmp_path):
    from alie import cli, install, lab_deploy

    seen = []
    monkeypatch.setattr(install, 'launch_worker', lambda *a, **kw: seen.append(('launch_worker', kw.get('client_compat'))))
    monkeypatch.setattr(lab_deploy, 'run_windows', lambda *a, **kw: seen.append(('run_windows', kw.get('client_compat'))))

    peaks = tmp_path / 'peaks.json'
    peaks.write_text('{}', encoding='utf-8')
    assert cli.main(['start', '--work', str(tmp_path), '--peaks', str(peaks), '--reviewed-budgets']) == 0
    assert cli.main(['start', '--work', str(tmp_path), '--peaks', str(peaks), '--reviewed-budgets', '--client-compat', 'zcode']) == 0

    prof = tmp_path / 'prof.json'
    prof.write_text('{}', encoding='utf-8')
    assert cli.main([
        'serve-lab', '--manifest', str(peaks), '--profile', str(prof),
        '--root', str(tmp_path), '--state', str(tmp_path), '--gpu', 'g0',
        '--isolated-lab', '--reviewed-upstream', '--client-compat', 'zcode',
    ]) == 0
    assert seen == [('launch_worker', None), ('launch_worker', 'zcode'), ('run_windows', 'zcode')]

    with pytest.raises(SystemExit):
        cli.main(['start', '--work', str(tmp_path), '--peaks', str(peaks), '--reviewed-budgets', '--client-compat', 'other'])
    monkeypatch.undo()
    with pytest.raises(ContractError, match='unsupported client compat'):
        lab_deploy.run_windows(tmp_path, {}, tmp_path, {}, 'g0', 'k' * 40, 8192, client_compat='invalid')


def test_web_rag_opt_in_and_guards():
    from alie.zcode_compat import maybe_enrich_messages_with_web_rag, route_query, should_fetch_web_rag

    msgs = [{'role': 'user', 'content': 'who is the current cm of tamil nadu'}]
    called = []

    def fake_fetcher(q):
        called.append(q)
        return [{'title': 'Tamil Nadu CM', 'url': 'https://en.wikipedia.org/wiki/M._K._Stalin', 'snippet': 'M. K. Stalin is the current Chief Minister of Tamil Nadu.'}]

    # Default disabled never fetches
    out_off, used_off = maybe_enrich_messages_with_web_rag(msgs, enabled=False, fetcher=fake_fetcher)
    assert not used_off and out_off == msgs and called == []

    # Meta-router distinguishes RETRIEVE vs DIRECT
    assert route_query('who is the current cm of tamil nadu')['action'] == 'RETRIEVE'
    assert route_query('write a python function to sort intervals')['action'] == 'DIRECT'
    assert route_query('hello')['action'] == 'DIRECT'

    # Secret or coding prompts never trigger outbound search
    assert not should_fetch_web_rag('what is the current value of sk-1234567890abcdef1234567890abcdef')
    assert not should_fetch_web_rag('def current_cm(): return 1;')

    # Opt-in factual query (even with ZCode <system-reminder> wrapper) injects untrusted web evidence into user turn
    wrapped_msgs = [{'role': 'user', 'content': '<system-reminder>workspace info</system-reminder>\nwho is the current cm of tamil nadu'}]
    out_on, used_on = maybe_enrich_messages_with_web_rag(wrapped_msgs, enabled=True, fetcher=fake_fetcher)
    assert used_on and len(called) == 1 and len(out_on) == 1
    assert out_on[0]['role'] == 'user' and 'UNTRUSTED_WEB_SEARCH_EVIDENCE' in out_on[0]['content']
    assert 'M. K. Stalin' in out_on[0]['content']

    # Subsequent non-RAG turn strips stale Web-RAG evidence from prior user turns
    follow_up = out_on + [
        {'role': 'assistant', 'content': 'M. K. Stalin'},
        {'role': 'user', 'content': 'write a python function to add two numbers'},
    ]
    out_clean, used_clean = maybe_enrich_messages_with_web_rag(follow_up, enabled=True, fetcher=fake_fetcher)
    assert not used_clean
    assert 'UNTRUSTED_WEB_SEARCH_EVIDENCE' not in out_clean[0]['content']
