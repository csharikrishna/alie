"""Generate one dependency-free OpenCode v1.19.6 native HF model-slot tool.

Lets users inspect Hugging Face GGUFs, check VRAM fit, list the active Ollama
slot, and pull a model directly inside OpenCode Web — with native approval
gating (``context.ask``) and live progress titles (``context.metadata``).
"""
from __future__ import annotations

import json

_TOOL = r'''
const baseUrl = __BASE_URL__;
const project = __PROJECT__;

function authHeaders(isJson) {
  const h = { "x-alie-project-id": project };
  const key = process.env.ALIE_EDGE_API_KEY;
  if (key) h.Authorization = "Bearer " + key;
  if (isJson) h["Content-Type"] = "application/json";
  return h;
}

export default {
  description: "Inspect Hugging Face GGUF models, list local Ollama models/slot, or pull a quant into Ollama. Use action='list', 'inspect', or 'pull'. Always inspect sizes and VRAM fit before pulling.",
  args: {
    action: { type: "string", enum: ["list", "inspect", "pull"], description: "Operation to perform." },
    url: { type: "string", maxLength: 512, description: "Hugging Face repo URL or hf.co/<org>/<repo> (for inspect/pull)." },
    quant: { type: "string", maxLength: 64, description: "Optional quant tag like Q4_K_M (for pull)." },
  },
  async execute(args, context) {
    const action = args?.action;
    if (action === "list") {
      context.metadata({ title: "ALIE · checking local Ollama slot", metadata: { phase: "list" } });
      try {
        const res = await fetch(baseUrl + "/v1/models/local", {
          headers: authHeaders(false), redirect: "error",
          signal: AbortSignal.any([context.abort, AbortSignal.timeout(10000)]),
        });
        if (!res.ok) return { title: "ALIE · slot unavailable (" + res.status + ")", output: "Could not list Ollama models (HTTP " + res.status + ")." };
        const data = await res.json();
        const loaded = (data.loaded || []).map(m => `${m.name} (ctx ${m.context_length ?? "?"}, VRAM ${m.vram_gib ?? "?"} GiB)`).join("; ") || "idle";
        const inst = (data.installed || []).map(m => `- ${m.name} (${m.size_gib ?? "?"} GiB)`).join("\n") || "(none)";
        return { title: "ALIE · " + (data.installed || []).length + " local models", output: `Loaded slot: ${loaded}\n\nInstalled:\n${inst}` };
      } catch {
        return { title: "ALIE · model list failed", output: "Failed to query local ALIE Edge gateway." };
      }
    }

    const url = typeof args?.url === "string" ? args.url.trim() : "";
    if (!url) return { title: "ALIE · missing url", output: "Provide a Hugging Face repo URL or hf.co/<org>/<repo>." };

    if (action === "inspect") {
      context.metadata({ title: "ALIE · inspecting Hugging Face GGUFs", metadata: { phase: "inspect" } });
      try {
        const res = await fetch(baseUrl + "/v1/models/hf/inspect", {
          method: "POST", headers: authHeaders(true), body: JSON.stringify({ url }), redirect: "error",
          signal: AbortSignal.any([context.abort, AbortSignal.timeout(20000)]),
        });
        const data = await res.json();
        if (!res.ok) return { title: "ALIE · inspect failed (" + res.status + ")", output: data?.error?.message || "Inspect failed." };
        const rows = (data.variants || []).map(v =>
          `- ${v.filename} | quant=${v.quant || "?"} | ${v.size_gib ?? "?"} GiB | ${v.vram_fit} | tag=${v.ollama_tag}`
        ).join("\n") || "(no GGUF files found)";
        const rec = data.recommended ? `\nRecommended: ${data.recommended.ollama_tag} (${data.recommended.size_gib} GiB, ${data.recommended.vram_fit})` : "";
        return { title: "ALIE · " + (data.variants || []).length + " GGUFs in " + data.repo_id,
          output: `Repo: ${data.repo_id}${data.total_vram_mib ? ` (GPU VRAM: ${Math.round(data.total_vram_mib)} MiB)` : ""}\n${rows}${rec}` };
      } catch {
        return { title: "ALIE · inspect interrupted", output: "Could not inspect Hugging Face repo." };
      }
    }

    if (action === "pull") {
      const quant = typeof args?.quant === "string" ? args.quant.trim() : "";
      await context.ask({
        permission: "alie_models",
        patterns: [url + (quant ? ":" + quant : "")],
        always: [],
        metadata: { destination: "local Ollama model pull" },
      });
      context.metadata({ title: "ALIE · starting model pull", metadata: { phase: "pull" } });
      let reader;
      try {
        const res = await fetch(baseUrl + "/v1/models/hf/pull", {
          method: "POST", headers: authHeaders(true), body: JSON.stringify({ url, quant: quant || undefined }),
          redirect: "error", signal: AbortSignal.any([context.abort, AbortSignal.timeout(1800000)]),
        });
        if (!res.ok || !res.body) return { title: "ALIE · pull rejected (" + res.status + ")", output: "Model pull rejected (HTTP " + res.status + ")." };
        reader = res.body.getReader();
        const dec = new TextDecoder();
        let buf = "", lastStatus = "starting", tag = url;
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          const lines = buf.split("\n"); buf = lines.pop() || "";
          for (const line of lines) {
            if (!line.trim()) continue;
            const ev = JSON.parse(line);
            if (ev.model) tag = ev.model;
            if (ev.status === "error") return { title: "ALIE · pull error", output: "Pull failed: " + (ev.error || "unknown") };
            lastStatus = ev.status + (ev.percent != null ? ` ${ev.percent}%` : "");
            context.metadata({ title: "ALIE · " + lastStatus, metadata: { phase: "pull", percent: ev.percent } });
          }
        }
        return { title: "ALIE · pulled " + tag, output: `Model ready in Ollama: ${tag}\nLast status: ${lastStatus}` };
      } catch {
        return { title: "ALIE · pull interrupted", output: "Model pull interrupted or timed out." };
      } finally {
        if (reader) { try { await reader.cancel(); } catch {} reader.releaseLock(); }
      }
    }

    return { title: "ALIE · invalid action", output: "Action must be 'list', 'inspect', or 'pull'." };
  },
};
'''


def render_models_tool(base_url: str, project: str) -> str:
    """Render the OpenCode v1.19.6 ``alie_models.js`` tool targeting ``base_url``."""
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    return _TOOL.replace("__BASE_URL__", json.dumps(root)).replace("__PROJECT__", json.dumps(project))
