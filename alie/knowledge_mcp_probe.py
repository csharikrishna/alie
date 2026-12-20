"""Real MCP SDK stdio negotiation against an isolated fixture workspace, no outbound access."""
import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path
from .common import ContractError
from .knowledge_store import KnowledgeStore


async def probe():
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    with tempfile.TemporaryDirectory(prefix='alie-mcp-probe-') as folder:
        path=Path(folder)/'knowledge.sqlite';s=KnowledgeStore(path,'mcp-probe')
        expected=s.ingest('document','fixture.md','fixture','ALIE handshake evidence zebratoken','fixture')['source_id']
        p=StdioServerParameters(command=sys.executable,args=['-m','alie.knowledge_mcp','--db',str(path),'--workspace','mcp-probe'])
        async with asyncio.timeout(45):
            async with stdio_client(p) as streams:
                async with ClientSession(*streams,read_timeout_seconds=15) as session:
                    init=await session.initialize()
                    listing=await session.list_tools();names={t.name for t in listing.tools}
                    if names!={'knowledge_search','code_search','symbol_lookup','source_read','adaptive_search','related_code'}:raise ContractError('unexpected MCP tools exposed')
                    result=await session.call_tool('knowledge_search',arguments={'query':'zebratoken','k':1})
                    body=result.structured_content
                    if result.is_error or not isinstance(body,dict) or body['results'][0]['source_id']!=expected:raise ContractError('MCP retrieval witness failed')
                    citation=await session.call_tool('source_read',arguments={'chunk_id':body['results'][0]['chunk_id']})
                    if citation.is_error or citation.structured_content['source_id']!=expected:raise ContractError('MCP citation witness failed')
        return {'completed':True,'tools':sorted(names),'protocol':init.protocol_version,'mode':'local_stdio_fixture','zcode_qualified':False,'production_approved':False}


def main():
    try:print(json.dumps(asyncio.run(probe()),indent=2));return 0
    except Exception as e:print(json.dumps({'completed':False,'error':type(e).__name__,'detail':str(e)[:200] if isinstance(e,ContractError) else 'Check reviewed SDK v2 and dependency installation.'}),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
