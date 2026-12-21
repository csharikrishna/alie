"""Lightweight, same-origin ALIE Edge dashboard with HF model-slot importer.

Zero external assets, libraries, or background polling. Strict CSP preserved.
"""
from fastapi.responses import HTMLResponse

_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ALIE Edge — Status &amp; Models</title>
<style>
body{font:15px/1.5 system-ui,sans-serif;max-width:980px;margin:2.2rem auto;padding:0 1rem;background:#0f172a;color:#e2e8f0}
h1{font-size:1.7rem;margin:0 0 .25rem}h2{font-size:1.15rem;margin:0 0 .75rem;color:#f1f5f9}
.card{background:#162033;border:1px solid #2a3952;border-radius:.65rem;padding:1.1rem 1.2rem;margin:1rem 0}
.row{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center}
input,button{font:inherit;padding:.5rem .7rem;border:1px solid #475569;border-radius:.4rem;background:#0f172a;color:#e2e8f0}
input[type=url],input[type=text]{flex:1;min-width:260px}
button{background:#38bdf8;color:#082f49;border-color:#38bdf8;font-weight:600;cursor:pointer}
button.sec{background:#1e293b;color:#e2e8f0;border-color:#475569}
button:disabled{opacity:.5;cursor:not-allowed}
table{width:100%;border-collapse:collapse;margin-top:.7rem;font-size:.9rem}
th,td{padding:.45rem .5rem;border-bottom:1px solid #243249;text-align:left}
.badge{display:inline-block;padding:.1rem .45rem;border-radius:99px;font-size:.78rem;font-weight:600}
.fits_gpu{background:#14532d;color:#86efac}.tight{background:#713f12;color:#fde047}
.cpu_spill{background:#7c2d12;color:#fdba74}.too_large{background:#7f1d1d;color:#fca5a5}
.unknown{background:#334155;color:#cbd5e1}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0b1120;padding:.85rem;border-radius:.5rem;font-size:.82rem;max-height:300px;overflow:auto}
small{color:#94a3b8}code{color:#7dd3fc}
</style>
<h1>ALIE Edge</h1>
<p><small>Local gateway health, active model slot, and Hugging Face GGUF importer. Token stays in this page; no polling or external CDN.</small></p>

<div class="card">
  <div class="row">
    <label for="key">Bearer token</label>
    <input type="password" id="key" autocomplete="off" placeholder="Optional if auth disabled">
    <button id="refresh">Refresh</button>
  </div>
  <p id="summary" role="status" style="margin:.7rem 0 0">Loading…</p>
</div>

<div class="card">
  <h2>Hugging Face GGUF Importer</h2>
  <div class="row">
    <input type="text" id="hfUrl" placeholder="Paste https://huggingface.co/org/repo-GGUF or hf.co/org/repo">
    <button id="inspectBtn">Inspect GGUFs</button>
  </div>
  <p id="hfStatus" style="margin:.6rem 0 0"><small>Paste a public GGUF repo link to check quant sizes and VRAM fit before downloading.</small></p>
  <div id="hfResults"></div>
</div>

<div class="card">
  <h2>Local Model Slot (Ollama)</h2>
  <div id="slotInfo"><small>Click Refresh to inspect installed and loaded models.</small></div>
</div>

<div class="card">
  <h2>Gateway JSON</h2>
  <pre id="data"></pre>
</div>

<script>
function hdrs(json){
  const k=document.getElementById('key').value;
  const h={};
  if(k) h['Authorization']='Bearer '+k;
  if(json) h['Content-Type']='application/json';
  return h;
}
function el(tag,attrs,text){
  const n=document.createElement(tag);
  if(attrs) for(const [k,v] of Object.entries(attrs)) n.setAttribute(k,v);
  if(text!=null) n.textContent=text;
  return n;
}
async function refreshModels(){
  const box=document.getElementById('slotInfo');
  try{
    const r=await fetch('/v1/models/local',{headers:hdrs(false),cache:'no-store',redirect:'error'});
    if(!r.ok){box.textContent='Model slot unavailable (HTTP '+r.status+')';return;}
    const j=await r.json();
    box.textContent='';
    const loaded=j.loaded||[];
    if(loaded.length){
      const p=el('p',{style:'margin:0 0 .5rem'});
      const m=loaded[0];
      p.textContent='Loaded slot: '+m.name+' · ctx '+(m.context_length??'—')+' · VRAM '+(m.vram_gib??'—')+' GiB ('+Math.round((m.vram_fraction??0)*100)+'%)';
      box.appendChild(p);
    }else{
      box.appendChild(el('p',{style:'margin:0 0 .5rem'},'Loaded slot: idle (no model in VRAM)'));
    }
    const inst=j.installed||[];
    if(!inst.length){box.appendChild(el('small',null,'No installed models reported.'));return;}
    const t=el('table'), hr=el('tr');
    hr.append(el('th',null,'Installed Model'),el('th',null,'Size (GiB)'));
    t.appendChild(hr);
    for(const row of inst){
      const tr=el('tr');
      tr.append(el('td',null,row.name||'—'),el('td',null,row.size_gib!=null?String(row.size_gib):'—'));
      t.appendChild(tr);
    }
    box.appendChild(t);
  }catch(e){box.textContent='Failed to load local models.';}
}
async function refresh(){
  const summary=document.getElementById('summary'), data=document.getElementById('data');
  try{
    const r=await fetch('/status',{headers:hdrs(false),cache:'no-store',redirect:'error'});
    if(!r.ok){summary.textContent='Status unavailable: HTTP '+r.status;data.textContent='';return;}
    const j=await r.json(),m=j.metrics||{},c=m.last_context||{};
    summary.textContent=(j.upstream?.ok?'Upstream reachable':'Upstream unavailable')+
      ' | Requests: '+(m.requests_total??0)+' | Saved est. tokens: '+(m.saved_prompt_tokens_est_total??0)+
      ' | Remaining est.: '+(c.remaining_tokens_est??'—')+
      ' | Pressure: '+(j.governor?.pressure_reason??'unknown')+' | Reasoning recovered: '+(m.reasoning_only_recovered??0);
    data.textContent=JSON.stringify(j,null,2);
  }catch(e){summary.textContent='Status request failed';data.textContent='';}
  await refreshModels();
}
async function pullModel(url,quant,btn){
  const st=document.getElementById('hfStatus');
  btn.disabled=true;
  st.textContent='Starting pull for '+(quant||'default')+'…';
  try{
    const r=await fetch('/v1/models/hf/pull',{
      method:'POST',headers:hdrs(true),cache:'no-store',redirect:'error',
      body:JSON.stringify({url,quant})
    });
    if(!r.ok){
      const txt=await r.text();
      st.textContent='Pull rejected (HTTP '+r.status+'): '+txt.slice(0,200);
      btn.disabled=false;return;
    }
    const reader=r.body.getReader(), dec=new TextDecoder();
    let buf='';
    while(true){
      const {value,done}=await reader.read();
      if(done) break;
      buf+=dec.decode(value,{stream:true});
      const lines=buf.split('\n'); buf=lines.pop()||'';
      for(const line of lines){
        if(!line.trim()) continue;
        try{
          const ev=JSON.parse(line);
          if(ev.status==='error'){st.textContent='Pull error: '+(ev.error||'unknown');btn.disabled=false;return;}
          st.textContent=ev.status+(ev.percent!=null?' — '+ev.percent+'%':'')+(ev.model?' ('+ev.model+')':'');
        }catch(_){}
      }
    }
    await refreshModels();
  }catch(e){st.textContent='Pull stream interrupted.';}
  btn.disabled=false;
}
async function inspectHf(){
  const url=document.getElementById('hfUrl').value.trim();
  const st=document.getElementById('hfStatus'), res=document.getElementById('hfResults');
  res.textContent='';
  if(!url){st.textContent='Enter a Hugging Face URL or hf.co/<org>/<repo> reference.';return;}
  st.textContent='Inspecting '+url+'…';
  try{
    const r=await fetch('/v1/models/hf/inspect',{
      method:'POST',headers:hdrs(true),cache:'no-store',redirect:'error',
      body:JSON.stringify({url})
    });
    const j=await r.json();
    if(!r.ok){st.textContent='Inspect failed (HTTP '+r.status+'): '+(j.error?.message||'error');return;}
    const vs=j.variants||[];
    if(!vs.length){st.textContent='No GGUF files found in '+j.repo_id+'.';return;}
    st.textContent=j.repo_id+' — '+vs.length+' GGUF file(s)'+(j.total_vram_mib?' (GPU VRAM: '+Math.round(j.total_vram_mib)+' MiB)':'')+'.';
    const t=el('table'), hr=el('tr');
    hr.append(el('th',null,'File'),el('th',null,'Quant'),el('th',null,'Size'),el('th',null,'VRAM Fit'),el('th',null,'Action'));
    t.appendChild(hr);
    for(const v of vs){
      const tr=el('tr');
      const fit=v.vram_fit||'unknown';
      const b=el('span',{'class':'badge '+fit},fit.replace('_',' '));
      const tdFit=el('td'); tdFit.appendChild(b);
      const tdAct=el('td');
      const btn=el('button',{'class':'sec'},'Pull');
      btn.addEventListener('click',()=>pullModel(url,v.quant||'',btn));
      tdAct.appendChild(btn);
      tr.append(el('td',null,v.filename),el('td',null,v.quant||'—'),el('td',null,v.size_gib!=null?v.size_gib+' GiB':'—'),tdFit,tdAct);
      t.appendChild(tr);
    }
    res.appendChild(t);
  }catch(e){st.textContent='Inspect request failed.';}
}
document.getElementById('refresh').addEventListener('click',refresh);
document.getElementById('inspectBtn').addEventListener('click',inspectHf);
refresh();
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
