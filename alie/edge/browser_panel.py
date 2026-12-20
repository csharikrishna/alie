"""Generate a small, read-only Manifest V3 activity panel for OpenCode Web.

The browser extension is optional and loaded manually, without modifying
OpenCode. It polls only the selected loopback gateway, for the current session.
"""
from __future__ import annotations

import json
from pathlib import Path

_BACKGROUND = r'''
const gateway = __GATEWAY__;
const project = __PROJECT__;
const webPort = __WEB_PORT__;
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message?.type !== "alie-activity") return;
  let origin;
  try { origin = new URL(sender.url); } catch { return; }
  if (origin.protocol !== "http:" || !["127.0.0.1", "localhost"].includes(origin.hostname)
      || (origin.port || "80") !== String(webPort)
      || typeof message.session !== "string" || !/^[A-Za-z0-9._-]{1,64}$/.test(message.session)) return;
  (async () => {
    try {
      const {token} = await chrome.storage.session.get("token");
      const headers = {"x-alie-project-id":project,"x-alie-session-id":message.session};
      if (token) headers.Authorization = "Bearer " + token;
      const response = await fetch(gateway, {headers,redirect:"error",cache:"no-store",signal:AbortSignal.timeout(2500)});
      if (!response.ok) { reply({error:"Gateway HTTP "+response.status}); return; }
      const data = await response.json();
      reply({events:Array.isArray(data.events)?data.events.slice(-48):[]});
    } catch { reply({error:"Local ALIE gateway unavailable"}); }
  })();
  return true;
});
'''

_CONTENT = r'''
(() => {
  if (location.protocol !== "http:" || !["127.0.0.1","localhost"].includes(location.hostname)
      || (location.port || "80") !== String(__WEB_PORT__) || document.getElementById("alie-research-activity")) return;
  const host = document.createElement("div");
  host.id = "alie-research-activity";
  const root = host.attachShadow({mode:"closed"});
  const style = document.createElement("style");
  style.textContent = `
    :host{position:fixed;right:18px;top:72px;z-index:2147483000;font:13px system-ui,sans-serif;color:#e2e8f0}
    button{font:inherit;cursor:pointer;border:1px solid #55766e;border-radius:8px;color:#edfdf6;background:#23443d;padding:8px 12px}
    section{margin-top:8px;width:min(360px,calc(100vw - 36px));background:#152129;border:1px solid #466568;border-radius:12px;box-shadow:0 10px 30px #0007;overflow:hidden}
    header{display:flex;align-items:center;justify-content:space-between;padding:12px;border-bottom:1px solid #39515b;font-weight:600}
    #status{padding:10px 12px;color:#b8d8d3}#body{max-height:55vh;overflow:auto;padding:0 12px 12px;line-height:1.5}
    .event{padding:7px 0;border-bottom:1px solid #30434d;color:#e2e8f0;overflow-wrap:anywhere}
    .time{font-size:11px;color:#a6bac6}a{color:#a9e9d2;display:block;overflow-wrap:anywhere;margin:3px 0}
    [hidden]{display:none!important}`;
  root.append(style);
  const toggle = document.createElement("button");
  toggle.textContent = "ALIE Research"; toggle.setAttribute("aria-expanded","false");
  const panel = document.createElement("section"); panel.hidden = true;
  const header = document.createElement("header"); header.textContent = "Live search activity";
  const close = document.createElement("button"); close.textContent = "Close"; header.append(close);
  const status = document.createElement("div"); status.id = "status"; status.setAttribute("role","status");
  const body = document.createElement("div"); body.id = "body";
  panel.append(header,status,body); root.append(toggle,panel); document.body.append(host);
  let timer, pending = false, lastSession = "", fingerprint = "";
  function sessionID() {
    // OpenCode v1 web route uses /session/<id>. A new chat has no id yet.
    const m = location.pathname.match(/\/session\/([A-Za-z0-9._-]{1,64})(?:\/|$)/);
    return m ? m[1] : "";
  }
  function label(e) {
    if (e.phase === "admission") return "Checking resource budget";
    if (e.phase === "discovery") return "Searching: " + (e.providers || []).join(", ");
    if (e.phase === "provider") return e.provider + " · " + e.status + (Number.isInteger(e.count) ? " · " + e.count + " results" : "");
    if (e.phase === "ranked") return "Ranked " + e.count + " sources";
    if (e.phase === "extracting") return "Reading " + e.count + " source pages";
    if (e.phase === "cache") return "Session cache hit · " + e.count + " sources";
    if (e.phase === "finished") return "Finished · " + e.status + (Number.isFinite(e.elapsed_ms) ? " · " + Math.round(e.elapsed_ms) + " ms" : "") + (Number.isInteger(e.count) ? " · " + e.count + " sources" : "");
    return "Research activity";
  }
  async function refresh() {
    if (panel.hidden || document.hidden || pending) return;
    const session = sessionID();
    if (session !== lastSession) { body.replaceChildren(); lastSession = session; fingerprint = ""; }
    if (!session) { status.textContent = "Open a chat to see its research activity."; return; }
    pending = true;
    try {
      const reply = await chrome.runtime.sendMessage({type:"alie-activity",session});
      if (session !== sessionID() || panel.hidden) return;
      if (!reply || reply.error) { status.textContent = reply?.error || "ALIE unavailable"; body.replaceChildren(); fingerprint=""; return; }
      const events = reply.events || [];
      status.textContent = events.length ? "Session-scoped · latest 5 minutes" : "Waiting for a web research request.";
      const nextFingerprint=JSON.stringify(events);
      if(nextFingerprint===fingerprint) return;
      fingerprint=nextFingerprint;
      body.replaceChildren();
      for (const event of events.slice(-16)) {
        const item = document.createElement("div"); item.className = "event";
        const text = document.createElement("div"); text.textContent = label(event);
        const date = document.createElement("div"); date.className = "time"; date.textContent = new Date(event.time*1000).toLocaleTimeString();
        item.append(text,date);
        if (event.phase === "finished" && Array.isArray(event.sources)) {
          for (const source of event.sources.slice(0,5)) {
            try {
              const url = new URL(source.url);
              if (url.protocol !== "https:" || url.username || url.password) continue;
              const a = document.createElement("a");
              a.href = url.href; a.target = "_blank"; a.rel = "noopener noreferrer";
              a.textContent = url.hostname + " · " + source.kind + " · " + source.provider;
              a.title = url.href; item.append(a);
            } catch {}
          }
        }
        body.append(item);
      }
      body.scrollTop = body.scrollHeight;
    } catch { status.textContent = "ALIE extension unavailable"; }
    finally { pending=false; }
  }
  function setOpen(open) {
    panel.hidden = !open; toggle.setAttribute("aria-expanded",String(open));
    clearInterval(timer); if (open) { refresh(); timer=setInterval(refresh,750); }
  }
  toggle.onclick=()=>setOpen(panel.hidden); close.onclick=()=>setOpen(false);
  window.addEventListener("pagehide",()=>clearInterval(timer));
})();
'''

_OPTIONS = '''<!doctype html><html lang="en"><meta charset="utf-8"><title>ALIE Research settings</title>
<h1>ALIE Research panel</h1><p>Set the optional local gateway Bearer key. It is kept only in browser-session extension storage.</p>
<label for="key">Gateway key</label><input id="key" type="password" autocomplete="off">
<button id="save">Save for this browser session</button><button id="clear">Clear</button>
<p id="status" role="status"></p><script src="options.js"></script></html>'''
_OPTIONS_JS = r'''
document.getElementById("save").onclick=async()=>{
  await chrome.storage.session.set({token:document.getElementById("key").value});
  document.getElementById("key").value="";
  document.getElementById("status").textContent="Saved for this browser session.";
};
document.getElementById("clear").onclick=async()=>{
  await chrome.storage.session.remove("token");
  document.getElementById("key").value="";
  document.getElementById("status").textContent="Cleared.";
};
'''


def write_browser_panel(directory: Path, *, gateway_port: int, web_port: int, project: str) -> None:
    if not 1 <= gateway_port <= 65535 or not 1 <= web_port <= 65535:
        raise ValueError("invalid browser panel port")
    # Chromium match patterns do not restrict port. Scripts independently
    # validate the configured OpenCode port and fetch only the fixed gateway.
    manifest = {
        "manifest_version": 3, "name": "ALIE Research Activity", "version": "1.0.0",
        "description": "Read-only local research events for OpenCode Web.",
        "permissions": ["storage"], "host_permissions": ["http://127.0.0.1/*"],
        "background": {"service_worker": "background.js"},
        "content_scripts": [{"matches": ["http://127.0.0.1/*", "http://localhost/*"],
                             "include_globs": [f"http://127.0.0.1:{web_port}/*", f"http://localhost:{web_port}/*"],
                             "js": ["content.js"], "run_at": "document_idle"}],
        "options_page": "options.html",
    }
    directory.mkdir(parents=True, exist_ok=False)
    files = {
        "manifest.json": json.dumps(manifest, indent=2),
        "background.js": _BACKGROUND.replace("__GATEWAY__", json.dumps(f"http://127.0.0.1:{gateway_port}/v1/research/activity"))
                                    .replace("__PROJECT__", json.dumps(project)).replace("__WEB_PORT__", str(web_port)),
        "content.js": _CONTENT.replace("__WEB_PORT__", str(web_port)),
        "options.html": _OPTIONS,
        "options.js": _OPTIONS_JS,
    }
    for name, data in files.items():
        with (directory / name).open("x", encoding="utf-8") as handle:
            handle.write(data)
