# Live Research — visible, bounded Web-RAG for OpenCode Web

## Architecture and selection

```text
OpenCode Web (one small native alie_web_search tool, approval required)
    │              └── optional local Chromium activity panel (current chat)
ALIE Edge /v1/research?stream=true     /v1/research/activity
    │
    ├── locked project + native session scope, RAM/VRAM admission
    ├── session TTL cache (5 min), provider circuit breakers
    ├── parallel discovery (single deadline):
    │     ├── anonymous Parallel hosted MCP (optional, broad web search)
    │     ├── operator-owned SearXNG JSON API (optional, broad web search)
    │     ├── Wikipedia MediaWiki search
    │     ├── DuckDuckGo Instant Answer (not full web search)
    │     └── Google News RSS (headlines)
    ├── lexical relevance ranking and deduplication
    ├── up to 2 DNS-pinned HTTPS source-page reads (no redirects)
    └── compact source excerpts/snippets + citations → local model
```

Why this combination:
- **Parallel hosted MCP:** [official anonymous access](https://github.com/parallel-web/search-mcp)
  and [search MCP](https://docs.parallel.ai/integrations/mcp/quickstart) offer
  no-key search at lower rate limits. Enable explicitly with `--parallel-search`.
  ALIE calls only `web_search` through the fixed HTTPS endpoint, parses
  bounded JSON or SSE responses, and retains returned source excerpts.
  This is a hosted provider, not local inference; it may throttle or become
  unavailable. It requires no paid API or additional local process.
- **SearXNG:** integrates the official [JSON search API](https://docs.searxng.org/dev/search_api.html)
  from [searxng/searxng](https://github.com/searxng/searxng). It is the recommended
  self-operated broad-web backend; no hosted search API key required, but it must be running
  locally and its upstream search engines can throttle or change. We use the
  stable HTTP contract, not an additional 14-tool MCP server.
- **Fixed public sources:** no keys, no extra process, low local overhead; fallback
  coverage is limited and not equivalent to a general web index.
- **Text extraction:** the existing secure `alie.knowledge_web` DNS-pinned
  transport is reused. A bounded standard-library paragraph extractor ranks
  passages; optional [Trafilatura](https://github.com/adbar/trafilatura) was
  evaluated for richer extraction but deliberately not added as another
  dependency. No Playwright, headless browser, embedding model, reranker model,
  vector service or external LLM.
- **Hosted MCP/search APIs:** not required; don't silently fall back to an
  external service requiring keys/credits. Online queries necessarily leave the
  machine for the selected search providers. Never send private code or secrets.
- **OpenCode Web visibility:** source audit at upstream v1.19.6
  (`f4e363c8295fa90a03dddc451882fffe8fbce357`) confirmed custom tool loading
  from `OPENCODE_CONFIG_DIR/tools`, session IDs and JSON-schema argument support.
  This version's generic unknown-tool renderer does not consistently expose
  output/title details, and its metadata callback may return a host Effect.
  Therefore the optional read-only browser panel displays real ALIE progress
  independently of that renderer. It does not modify the OpenCode build.

## GTX 1650 daily setup (Windows)

Start the already-verified Ollama 16k-q8 profile. From the combined branch:

```powershell
python -m alie.edge.setup --workspace "C:\Users\cshar\Documents\Test_ALIE" --model "qwen3.5-4b-salieri:q4_k_m" --context 16384 --output 1024 --compact-tools --lean-agent --memory --online --web-mode auto --parallel-search --state-dir "$HOME\.alie\research-v1"
```

Use your ALIE venv Python in place of `python`. The generated state directory
is new and separate from older profiles. Follow the printed two terminal
launch commands (Edge and OpenCode); both `OPENCODE_CONFIG_CONTENT` and
`OPENCODE_CONFIG_DIR` must be set for the native research tool. The tool file
uses no extra MCP server/socket. Verify the effective OpenCode tools because
earlier global or project settings may merge.

- For this 4 GB GPU, **automatic mode plus the activity panel** is recommended
  for minimum time-to-answer: the backend routes and retrieves before inference,
  without requiring an additional LLM tool-call round trip. The explicit
  `--online --parallel-search` opt-ins authorize public queries to these
  providers; unsafe/private queries are rejected. Use `--web-mode visible`
  if you want OpenCode's per-search approval instead.
- Online visible mode is the default for newly generated online profiles. The
  StateGate router adds a short hint on a web-sensitive turn, and OpenCode calls
  the research tool. A model may ignore the hint: `--force-research-tool`
  adds a named `tool_choice`, only when the upstream implementation is known
  to support it. Do not enable blindly; some Ollama-compatible servers ignore
  or reject named tool choice. If neither works, use `--web-mode auto`, which
  injects the evidence without a tool call. The two modes are mutually exclusive:
  visible mode does not also prefetch hidden evidence.
- The native tool asks permission before any web request and uses the real
  OpenCode session ID. Approving always for public web within that session is
  an explicit user decision. The gateway rejects unsafe queries and critical
  resource pressure; approved lightweight research can run under soft pressure.
- `--snippets-only` disables page extraction for lower latency. Default budget
  is 4 seconds of provider/page collection (not queue or model inference);
  `--research-deadline` sets 0.3–10 seconds. OS DNS/TLS/reads may still outlast
  the wait; outstanding jobs retain bounded slots until actually finished.
- `--online` is the only opt-in to public web traffic. Omitting it enables
  offline behavior. Existing coding tools and approval rules remain unchanged.
- Earlier ALIE research tool outputs are transiently shortened in upstream
  context on a later user turn, keeping call IDs and compact public citations.
  The full original OpenCode transcript is unchanged; use
  `research_prune_history: false` if old excerpts are still needed.

### Broad web: optional hosted Parallel search

Add `--parallel-search` (or set `parallel_search: true` in the generated YAML).
The gateway only sends the approved, filtered public question to
`https://mcp.parallel.ai/mcp`, not workspace files, model history, local
project/session identifiers or keys. The fixed public fallbacks run concurrently
under the same deadline. If the anonymous service throttles or fails, ALIE
continues with the available sources; no paid endpoint is attempted. This
provider is optional and disabled by default. Test its anonymous access and
actual source coverage on your machine before relying on it.

### Broad web: optional SearXNG

Follow [official SearXNG installation](https://docs.searxng.org/admin/installation.html)
or the [official Docker deployment](https://github.com/searxng/searxng-docker).
Select a reviewed release and pin that version/image; ALIE does not install
or download containers automatically. Bind the host service to literal loopback
(e.g. `127.0.0.1:8888`), never publish it to the LAN. In SearXNG settings enable
the JSON format (combine with the rest of your existing settings):

```yaml
use_default_settings: true
search:
  formats:
    - html
    - json
```

Run a passive test:

```powershell
Invoke-RestMethod "http://127.0.0.1:8888/search?q=python%20release&format=json"
```

Add `--searxng-url "http://127.0.0.1:8888/search"` when generating a profile
(or set `searxng_url` in the generated Edge YAML and restart Edge). A 403 means
JSON is not enabled. Fixed public providers still run concurrently as fallbacks.
Do not route to untrusted public SearXNG instances; many disable JSON and query
privacy/reliability vary. When free RAM is only 3–5 GB, avoid launching Docker
Desktop solely for research until you measure its memory cost; use the no-extra-
process fallback first.

## See real activity inside OpenCode Web

The setup command also generates a **browser-panel/** directory (skip with
`--no-browser-panel`). For Chrome or Edge:

1. Open the browser's extensions page, enable Developer mode, choose **Load
   unpacked**, and select the printed browser-panel directory. If Edge uses
   Bearer auth, enter the key from the extension's Options page; it is stored
   only in extension browser-session storage.
2. Open OpenCode Web on the configured local port (default 4096). Reload once.
   Click the **ALIE Research** button at the top-right. The panel only polls
   while it is open and the page visible. Close it to stop polling.
3. Start a new Build chat and ask for current Python release documentation.
   In visible mode, approve the public web research. Watch real stages: admission, parallel
   providers, ranked sources, page extraction and final counts, time and
   links. Repeating the same query should display a cache hit. The activity
   UI works for both visible and automatic modes.
4. The panel uses the current `/session/<id>` route and a locked project profile.
   It reads only that session's bounded five-minute activity; queries, raw
   excerpts, private project contents and tokens are not logged in events.
   The optional key is never embedded in generated JavaScript.

The native tool returns compact evidence and source URLs to the model. The
panel does not rely on OpenCode's generic tool renderer showing output; it
uses the actual local gateway events. It is a read-only extension, not a
frontend fork or a proxy injecting code into OpenCode. Chromium permits
loopback host permission by host rather than exact port; the scripts enforce
the selected OpenCode port and fixed gateway URL themselves.

## Performance & qualification

```powershell
# Reproducible simulated provider latency and session-cache benchmark.
python -m alie.edge.research_benchmark --synthetic --runs 5
# Actual public lookup twice, scoped to a fresh benchmark session.
python -m alie.edge.research_benchmark --query "current Python programming language release"
```

Local CPU evidence (five paired deterministic synthetic runs, three provider
delays of 160/280/420 ms, no network): sequential median **860.53 ms**,
parallel median **421.21 ms**, **51.1%** reduction with three identical sources;
same-scope TTL-cache median **0.017 ms**. A real HTTP test also exercises an
operator-owned loopback SearXNG-style JSON endpoint. These results do not
establish live internet latency or source accuracy.

The external provider smoke attempt on the development host returned zero
sources because public DNS resolution was unavailable for all three hosts.
It correctly reported no evidence, not a fabricated answer. Anonymous Parallel protocol handling (stateless, initialization fallback, SSE)
is covered with mocked responses; actual hosted access is not verified here. Actual public
provider latency, page extraction quality, Windows Chrome/Edge panel rendering,
OpenCode tool dispatch and Ollama named-tool-choice support require owner
verification.

Physical validation: run both visible and automatic modes; exercise public
framework docs, current news and a niche general query with SearXNG enabled;
record source relevance, first provider event, total search time, cache-hit
latency, failures, token cost and final citation accuracy. Confirm no network
calls on ordinary coding turns, no cross-session cache leakage, approved-only
tool execution, critical-pressure rejection, no raw code/credentials outbound,
and no duplicate hidden lookup in visible mode. Compare snippets-only and
page-excerpt modes. Keep single-flight GPU inference until you measure RAM and
VRAM on the GTX 1650 and then the RTX 3060.
