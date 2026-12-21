"""Generate one dependency-free OpenCode v1.19.6 native project-memory tool.

Allows saving, searching, listing, and deleting workspace-scoped SQLite FTS5
memory notes directly inside OpenCode Web chat (no fork required).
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
  description: "Manage persistent project memory for this workspace. Use action='save', 'search', 'list', or 'delete'. Never store secrets, API keys, or raw private files.",
  args: {
    action: { type: "string", enum: ["save", "search", "list", "delete"], description: "Memory action." },
    content: { type: "string", maxLength: 1000, description: "Short factual decision or note (for save)." },
    query: { type: "string", maxLength: 200, description: "Search text (for search)." },
    id: { type: "string", maxLength: 128, description: "Memory ID (for delete)." },
  },
  async execute(args, context) {
    const action = args?.action;
    try {
      if (action === "list" || action === "search") {
        const q = action === "search" && typeof args?.query === "string" ? "?q=" + encodeURIComponent(args.query.trim()) : "";
        const res = await fetch(baseUrl + "/v1/memory" + q, {
          headers: authHeaders(false), redirect: "error",
          signal: AbortSignal.any([context.abort, AbortSignal.timeout(8000)]),
        });
        if (!res.ok) return { title: "ALIE · memory unavailable (" + res.status + ")", output: "Memory query failed (HTTP " + res.status + ")." };
        const data = await res.json();
        const items = data.items || [];
        const text = items.map(i => `- [${i.id}] ${i.content}`).join("\n") || "(no matching memory entries)";
        return { title: "ALIE · " + items.length + " memory notes", output: text };
      }

      if (action === "save") {
        const content = typeof args?.content === "string" ? args.content.trim() : "";
        if (!content) return { title: "ALIE · empty memory", output: "Provide short factual content to save." };
        const res = await fetch(baseUrl + "/v1/memory", {
          method: "POST", headers: authHeaders(true), body: JSON.stringify({ content }), redirect: "error",
          signal: AbortSignal.any([context.abort, AbortSignal.timeout(8000)]),
        });
        const data = await res.json();
        if (!res.ok) return { title: "ALIE · memory save rejected (" + res.status + ")", output: data?.error?.message || "Save rejected." };
        return { title: "ALIE · saved memory", output: `Saved [${data.id}]: ${content}` };
      }

      if (action === "delete") {
        const id = typeof args?.id === "string" ? args.id.trim() : "";
        if (!id) return { title: "ALIE · missing id", output: "Provide the memory id to delete." };
        await context.ask({
          permission: "alie_memory",
          patterns: ["delete:" + id],
          always: [],
          metadata: { destination: "scoped project memory" },
        });
        const res = await fetch(baseUrl + "/v1/memory/" + encodeURIComponent(id), {
          method: "DELETE", headers: authHeaders(false), redirect: "error",
          signal: AbortSignal.any([context.abort, AbortSignal.timeout(8000)]),
        });
        if (!res.ok) return { title: "ALIE · delete failed (" + res.status + ")", output: "Delete failed (HTTP " + res.status + ")." };
        return { title: "ALIE · deleted memory", output: `Deleted memory entry ${id}.` };
      }

      return { title: "ALIE · invalid action", output: "Action must be 'save', 'search', 'list', or 'delete'." };
    } catch {
      return { title: "ALIE · memory request failed", output: "Failed to reach local ALIE Edge memory store." };
    }
  },
};
'''


def render_memory_tool(base_url: str, project: str) -> str:
    """Render the OpenCode v1.19.6 ``alie_memory.js`` tool targeting ``base_url``."""
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    return _TOOL.replace("__BASE_URL__", json.dumps(root)).replace("__PROJECT__", json.dumps(project))
