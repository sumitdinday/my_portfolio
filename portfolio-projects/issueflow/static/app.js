"use strict";
const byId = id => document.getElementById(id);
const state = {offset:0, limit:10, total:0, editing:null, view:"dashboard", request:0};
const fields = ["title","description","status","priority","severity","assignee","component"];
const form = byId("issue-form"), dialog = byId("editor");
const statuses = {"Open":"open","In progress":"progress","In review":"review","Resolved":"resolved"};
const escapeHTML = v => String(v ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const code = id => "ISS-"+String(id).padStart(3,"0");
const time = iso => new Date(iso).toLocaleString(undefined,{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"});
const show = (el,text) => {el.textContent=text;el.hidden=!text};
async function api(path,options={}) {
  const r=await fetch("/api/"+path,{...options,headers:{"Content-Type":"application/json",...(options.headers||{})}});
  const data=await r.json();
  if(!r.ok) {
    const detail=Array.isArray(data.detail)?data.detail.map(x=>x.loc.at(-1)+": "+x.msg).join("; "):data.detail;
    throw new Error(detail||"Request failed ("+r.status+")");
  }
  return data;
}
function statusBadge(s){return '<span class="badge '+s.toLowerCase().replaceAll(" ","-")+'">● '+escapeHTML(s)+'</span>'}
function priorityBadge(p){return '<span class="priority '+p.toLowerCase()+'">◆ '+escapeHTML(p)+'</span>'}
function toast(message){show(byId("toast"),message);setTimeout(()=>show(byId("toast"),""),2500)}
async function dashboard(){
 const d=await api("dashboard");
 const metrics=[
   ["Total issues",d.total,"All tracked work","☷"],
   ["In progress",d.by_status["In progress"]+d.by_status["In review"],"Active and under review","◈"],
   ["Resolved",d.by_status.Resolved,(d.total?Math.round(d.by_status.Resolved/d.total*100):0)+"% resolution rate","✓"],
   ["Critical open",d.unresolved_critical,"Needs attention","⚑"]
 ];
 byId("stats").innerHTML=metrics.map(([name,n,note,icon])=>'<article class="stat"><div class="stat-label">'+escapeHTML(name)+'<span aria-hidden="true">'+icon+'</span></div><strong class="stat-value">'+n+'</strong><p class="stat-note">'+escapeHTML(note)+'</p></article>').join("");
 byId("status-bars").innerHTML=Object.entries(d.by_status).map(([name,n])=>'<div class="bar-row"><span>'+escapeHTML(name)+'</span><div class="bar-track"><div class="bar-fill bar-'+statuses[name]+'" style="width:'+(d.total?n/d.total*100:0)+'%"></div></div><span class="bar-count">'+n+'</span></div>').join("");
 byId("activity").innerHTML=d.recent_activity.length?d.recent_activity.slice(0,4).map(x=>'<div class="activity-row"><span class="activity-icon">'+(x.action==="created"?"+":"↻")+'</span><div class="activity-text"><strong>'+code(x.issue_id)+" "+escapeHTML(x.action)+'</strong><p>'+escapeHTML(x.title)+'</p></div><time datetime="'+escapeHTML(x.created_at)+'">'+escapeHTML(time(x.created_at))+'</time></div>').join(""):'<p class="sub">No recent activity.</p>';
 const sel=byId("component-filter"), old=sel.value;
 sel.replaceChildren(new Option("All components",""),...d.components.map(v=>new Option(v,v)));
 if(d.components.includes(old))sel.value=old;
}
async function issues(){
 const seq=++state.request, p=new URLSearchParams({limit:state.limit,offset:state.offset,sort:byId("sort").value});
 for(const [key,id] of [["q","search"],["status","status-filter"],["priority","priority-filter"],["component","component-filter"]])if(byId(id).value)p.set(key,byId(id).value);
 const page=await api("issues?"+p);
 if(seq!==state.request)return;
 if(state.offset>=page.total&&state.offset){state.offset=Math.max(0,Math.floor((page.total-1)/state.limit)*state.limit);return issues()}
 state.total=page.total;
 byId("issues").innerHTML=page.items.map(x=>'<tr><td><button class="issue-button" data-id="'+x.id+'"><span class="issue-id">'+code(x.id)+'</span>'+escapeHTML(x.title)+'</button></td><td>'+statusBadge(x.status)+'</td><td>'+priorityBadge(x.priority)+'</td><td>'+(x.assignee?'<span class="avatar">'+escapeHTML(x.assignee.slice(0,1).toUpperCase())+'</span>'+escapeHTML(x.assignee):'Unassigned')+'</td><td>'+escapeHTML(x.component||"—")+'</td><td>'+escapeHTML(time(x.updated_at))+'</td></tr>').join("");
 byId("empty").hidden=!!page.items.length;
 byId("issue-count").textContent=page.total+" "+(page.total===1?"issue":"issues");
 byId("page-info").textContent=page.total?(state.offset+1)+"–"+(state.offset+page.items.length)+" of "+page.total:"0 issues";
 byId("prev").disabled=state.offset===0;
 byId("next").disabled=state.offset+page.items.length>=page.total;
}
async function refresh(){
 try{show(byId("error"),"");await dashboard();await issues()}
 catch(e){show(byId("error"),e.message)}
}
async function filter(){state.offset=0;try{await issues();show(byId("error"),"")}catch(e){show(byId("error"),e.message)}}
function edit(item){
 state.editing=item||null;form.reset();show(byId("form-error"),"");
 byId("dialog-heading").textContent=item?code(item.id)+" · Edit issue":"New issue";
 byId("dialog-kicker").textContent=item?"ISSUE DETAILS":"CREATE AN ISSUE";
 byId("save").textContent=item?"Save changes":"Create issue";
 byId("history-section").hidden=!item;
 if(item){
  for(const key of fields)form.elements[key].value=item[key];
  byId("history").innerHTML=item.history.map(event=>'<div class="history-item"><strong>'+escapeHTML(event.action==="created"?"Issue created":"Issue updated")+'</strong><small>'+escapeHTML(time(event.created_at))+'</small>'+Object.entries(event.changes).map(([key,value])=>'<span>'+escapeHTML(key)+': '+(value.from!==null?escapeHTML(value.from)+' → ':"")+escapeHTML(value.to)+'</span>').join("")+'</div>').join("");
 }
 dialog.showModal();form.elements.title.focus();
}
async function openIssue(id){
 try{edit(await api("issues/"+id))}catch(e){show(byId("error"),e.message)}
}
byId("issues").addEventListener("click",e=>{const b=e.target.closest("[data-id]");if(b)openIssue(b.dataset.id)});
byId("new-issue").onclick=()=>edit(null);
for(const id of ["cancel","close"])byId(id).onclick=()=>dialog.close();
form.addEventListener("submit",async e=>{
 e.preventDefault();const data=Object.fromEntries(fields.map(f=>[f,form.elements[f].value]));
 const old=state.editing; if(old)data.version=old.version;
 byId("save").disabled=true;
 try {
   const saved=await api(old?"issues/"+old.id:"issues",{method:old?"PUT":"POST",body:JSON.stringify(data)});
   dialog.close();toast(code(saved.id)+(old?" updated":" created"));state.offset=0;await refresh();
 } catch(err){show(byId("form-error"),err.message)}
 finally{byId("save").disabled=false}
});
let timer;byId("search").addEventListener("input",()=>{clearTimeout(timer);timer=setTimeout(filter,200)});
for(const id of ["status-filter","priority-filter","component-filter","sort"])byId(id).addEventListener("change",filter);
byId("clear-filters").onclick=()=>{for(const id of ["search","status-filter","priority-filter","component-filter"])byId(id).value="";byId("sort").value="recent";filter()};
byId("prev").onclick=()=>{state.offset=Math.max(0,state.offset-state.limit);issues().catch(e=>show(byId("error"),e.message))};
byId("next").onclick=()=>{state.offset+=state.limit;issues().catch(e=>show(byId("error"),e.message))};
document.querySelectorAll("[data-view]").forEach(b=>b.onclick=()=>{
 state.view=b.dataset.view;document.querySelectorAll("[data-view]").forEach(x=>x.classList.toggle("active",x===b));
 const overview=state.view==="dashboard";byId("overview").hidden=!overview;
 byId("current-view").textContent=overview?"Overview":"All issues";byId("page-title").textContent=overview?"Issue overview":"All issues";
 byId("page-description").textContent=overview?"Track your team's progress, identify blockers and keep delivery on course.":"Search, prioritize and manage your work in one place.";
});
refresh();
