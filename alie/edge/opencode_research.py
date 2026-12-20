"""Generate one dependency-free OpenCode v1.19.6 native research tool.

The version's registry accepts raw JSON-schema argument entries alongside Zod.
The tool executes only against a fixed local gateway and uses native tool
metadata updates for real NDJSON progress; no custom frontend patch required.
"""
from __future__ import annotations

import json

_TOOL = r'''
const endpoint = __ENDPOINT__;
const project = __PROJECT__;

function progressTitle(event) {
  if (event.phase === "admission") return "ALIE · checking resource budget";
  if (event.phase === "discovery") return "ALIE · searching " + event.providers.length + " providers";
  if (event.phase === "provider") return "ALIE · " + event.provider + " " + event.status;
  if (event.phase === "ranked") return "ALIE · ranked " + event.count + " sources";
  if (event.phase === "extracting") return "ALIE · reading " + event.count + " source pages";
  if (event.phase === "cache") return "ALIE · session cache hit";
  return "ALIE · researching";
}

export default {
  description: "Search live public web sources. Use for current facts, online documentation and external research; cite returned URLs. Send only short public terms, never project code, private paths, credentials or personal data.",
  args: { query: { type: "string", maxLength: 500, description: "Short public search query." } },
  async execute(args, context) {
    if (typeof args?.query !== "string" || !args.query.trim() || args.query.length > 500)
      return { title: "ALIE · invalid query", output: "Provide a short public search query." };
    // This is the actual OpenCode permission gate; approval happens before
    // any external search, even if the model selected a tool automatically.
    await context.ask({ permission: "alie_web_search", patterns: ["public-web"],
      always: ["public-web"], metadata: { destination: "public web providers" } });
    const events = [];
    context.metadata({ title: "ALIE · connecting to local gateway", metadata: { phase: "connecting" } });
    let reader;
    try {
      const headers = { "Content-Type": "application/json", "x-alie-project-id": project,
        "x-alie-session-id": context.sessionID };
      const key = process.env.ALIE_EDGE_API_KEY;
      if (key) headers.Authorization = "Bearer " + key;
      const response = await fetch(endpoint, { method: "POST", headers,
        body: JSON.stringify({ query: args.query }), redirect: "error",
        signal: AbortSignal.any([context.abort, AbortSignal.timeout(20000)]) });
      if (!response.ok) {
        return { title: "ALIE · unavailable (" + response.status + ")",
          output: "Public research was refused or unavailable (HTTP " + response.status + "). Do not invent current facts." };
      }
      if (!response.body) throw new Error("Empty research response");
      reader = response.body.getReader();
      let buffer = "", total = 0, result;
      const decoder = new TextDecoder();
      while (true) {
        const chunk = await reader.read();
        if (chunk.done) break;
        total += chunk.value.byteLength;
        if (total > 65536) throw new Error("Research response exceeded limit");
        buffer += decoder.decode(chunk.value, { stream: true });
        let newline;
        while ((newline = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, newline);
          buffer = buffer.slice(newline + 1);
          if (!line) continue;
          const event = JSON.parse(line);
          if (event.type === "progress") {
            const title = progressTitle(event);
            events.push({ phase: event.phase, provider: event.provider, status: event.status, count: event.count });
            context.metadata({ title, metadata: { phase: event.phase, events: events.slice(-20) } });
          } else if (event.type === "result") result = event;
          else if (event.type === "error") {
            return { title: "ALIE · research unavailable", output: "Research failed: " + event.status + ". Do not invent current facts." };
          }
        }
      }
      if (!result || typeof result.output !== "string" || !Array.isArray(result.sources))
        throw new Error("No final research result");
      const label = result.sources.length + " sources · " + Math.round(result.elapsed_ms) + " ms" +
        (result.cache_hit ? " · cached" : "");
      const title = "ALIE · " + label;
      // The expandable native tool output contains evidence and actual activity
      // details; the model receives the compact same output, not a web page dump.
      const trace = events.filter(e => e.provider)
        .map(e => e.provider + ": " + e.status).join(", ");
      return { title, output: result.output + "\n\nResearch: " + label +
          (trace ? "\nProviders: " + trace : ""),
        metadata: { phase: "finished", elapsed_ms: result.elapsed_ms,
          sources: result.sources, cache_hit: result.cache_hit, events: events.slice(-20) } };
    } catch (error) {
      // Do not surface a URL, token, query, stack trace or private error detail.
      return { title: "ALIE · research interrupted", output: "Public research interrupted or timed out. Do not invent current facts." };
    } finally {
      if (reader) {
        try { await reader.cancel(); } catch {}
        reader.releaseLock();
      }
    }
  }
};
'''


def render_research_tool(port: int, project: str) -> str:
    return _TOOL.replace("__ENDPOINT__", json.dumps(f"http://127.0.0.1:{port}/v1/research?stream=true")).replace(
        "__PROJECT__", json.dumps(project))
