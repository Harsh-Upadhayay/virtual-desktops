"use strict";
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const $=id=>document.getElementById(id),msg=t=>$("msg").textContent=t;
async function api(m,p,b){const r=await fetch(p,{method:m,headers:{"Content-Type":"application/json"},body:b?JSON.stringify(b):undefined});const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.error||r.status);return j}
function link(label,url,open){return `<span>${label}</span><code>${esc(url)}</code><button type="button" data-copy="${esc(url)}">Copy</button>`}
async function load(){try{const l=await api("GET","/api/browsers");
$("list").innerHTML=l.length?l.map(b=>`<div class="card"><div class="row"><div><span class="name">${esc(b.name)}</span> <span class="st">${esc(b.kind)}</span> <span class="st ${esc(b.state)}">${esc(b.state)}</span></div>
<div><a href="${esc(b.desktop)}" target="_blank" rel="noopener"><button type="button" class="p">Open ${b.kind==="desktop"?"desktop":"browser"}</button></a> <button type="button" data-restart="${esc(b.name)}">Restart</button> <button type="button" class="d" data-del="${esc(b.name)}">Delete</button>${b.spec.persistent?` <button type="button" class="d" data-del="${esc(b.name)}" data-drop="1">Delete + forget ${b.kind==="desktop"?"files":"sign-ins"}</button>`:""}</div></div>
<div class="links">${link("MCP (tailnet)",b.mcp)}${link("MCP (cluster)",b.mcp_cluster)}${link("Files",b.files)}${link("Files (cluster)",b.files_cluster)}</div>
<div class="sub" style="margin:8px 0 0">${b.spec.persistent?"Kept on disk":"Fresh each restart"}${b.kind==="desktop"?(b.spec.shell?" · agents can use the shell":" · no agent shell"):""} · created ${esc(b.spec.created)}</div></div>`).join(""):`<p class="empty">No browsers yet. Create one on the right.</p>`}catch(e){$("list").innerHTML=`<p class="empty">Could not list browsers: ${esc(e.message)}</p>`}}
document.addEventListener("click",async e=>{const t=e.target;
if(t.dataset.copy){navigator.clipboard.writeText(t.dataset.copy).then(()=>{t.textContent="Copied"},()=>{t.textContent="Select it"});}
if(t.dataset.restart){await api("POST",`/api/browsers/${t.dataset.restart}/restart`).catch(x=>msg(x.message));load()}
if(t.dataset.del){const n=t.dataset.del;if(t.dataset.confirm!=="1"){t.dataset.confirm="1";t.textContent="Click again to delete";return}
const drop=t.dataset.drop==="1";await api("DELETE",`/api/browsers/${n}?profile=${drop?1:0}`).catch(x=>msg(x.message));load()}});
$("f").addEventListener("submit",async e=>{e.preventDefault();msg("Creating…");
try{await api("POST","/api/browsers",{kind:$("kind").value,shell:$("shell").checked,packages:$("pkgs").value,name:$("n").value,persistent:$("persist").checked,start_url:$("url").value,memory:$("mem").value,chrome_flags:$("flags").value,node:$("node").value});msg("Created. It takes a minute or two to start (a desktop's first start downloads about 2–3 GB).");$("f").reset();kindSync();load()}catch(x){msg(x.message)}});
const kindSync=()=>{const d=$("kind").value==="desktop";$("deskopts").hidden=!d;$("browseropts").hidden=d;$("flagopts").hidden=d;$("mem").value=d?"6Gi":"3Gi"};
$("kind").addEventListener("change",kindSync);kindSync();
load();setInterval(load,10000);
