"""Small read-only, same-origin dashboard. No assets, libraries, or polling."""
from fastapi.responses import HTMLResponse

_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ALIE Edge status</title>
<style>
body{font:16px system-ui,sans-serif;max-width:950px;margin:3rem auto;padding:0 1rem;background:#131920;color:#e3eaf1}
h1{font-size:1.8rem}input,button{font:inherit;padding:.55rem;border:1px solid #64748b;border-radius:.35rem}
button{background:#bce5dd;color:#152626;cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#202a35;padding:1rem;border-radius:.5rem}
small{color:#b9c6d3}a{color:#bce5dd}
</style><h1>ALIE Edge</h1><p>Local gateway health, context use and routing.</p>
<label for="key">Bearer token (only if configured)</label>
<input type="password" id="key" autocomplete="off"><button id="refresh">Refresh</button>
<p id="summary" role="status">Loading…</p><pre id="data"></pre>
<small>Read-only. Token remains in this page; no background polling or external requests.</small>
<script>
async function refresh(){
  const key=document.getElementById('key').value;
  const headers=key?{'Authorization':'Bearer '+key}:{};
  const summary=document.getElementById('summary'), data=document.getElementById('data');
  try{
    const r=await fetch('/status',{headers,cache:'no-store',redirect:'error'});
    if(!r.ok){summary.textContent='Status unavailable: HTTP '+r.status;data.textContent='';return;}
    const j=await r.json(),m=j.metrics||{},c=m.last_context||{};
    summary.textContent=(j.upstream?.ok?'Upstream reachable':'Upstream unavailable')+
      ' | Requests: '+(m.requests_total??0)+' | Saved estimated tokens: '+(m.saved_prompt_tokens_est_total??0)+
      ' | Last remaining estimated tokens: '+(c.remaining_tokens_est??'—')+
      ' | Pressure: '+(j.governor?.pressure_reason??'unknown')+' | Pressure bypasses: '+(m.pressure_bypasses??0)+' | Reasoning-only finals: '+(m.reasoning_only_finals??0);
    data.textContent=JSON.stringify(j,null,2);
  }catch(e){summary.textContent='Status request failed';data.textContent='';}
}
document.getElementById('refresh').addEventListener('click',refresh);refresh();
</script></html>"""


def dashboard_response() -> HTMLResponse:
    # Static, no untrusted interpolation. Prevent framing, caching and
    # cross-origin asset loads; script/style are fixed inline source.
    return HTMLResponse(_PAGE, headers={
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    })
