
(() => {
"use strict";
const $ = id => document.getElementById(id);
const days = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"];
let state=null, proposal=null, strategy="stable", showCurrent=false, busy=false;
let label="Approved schedule changes", toastTimer=null, owner="";
const esc = v => String(v ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const clock = m => String(Math.floor(m/60)).padStart(2,"0")+":"+String(m%60).padStart(2,"0");
const minutes = s => {const [h,m]=s.split(":").map(Number);return h*60+m;};
const slot = s => s ? days[s.day].slice(0,3)+" "+clock(s.start) : "Unscheduled";

function toast(message,error=false){
  $("toast").textContent=message;
  $("toast").className="show"+(error?" error":"");
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>$("toast").className="",error?6500:3200);
}
async function api(path,body){
  const opts={credentials:"same-origin",headers:{}};
  if(owner) opts.headers["X-Tinsel-Owner"]=owner;
  if(body!==undefined){opts.method="POST";opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(body);}
  const r=await fetch(path,opts);
  let data;
  try{data=await r.json();}catch{throw new Error("The server returned an unreadable response.");}
  if(!r.ok) throw new Error(data.error||"Request failed");
  return data;
}
async function run(fn){
  if(busy){toast("Please wait for the current action to finish.");return;}
  busy=true;document.body.classList.add("busy");controls();
  try{await fn();}
  catch(e){
    toast(e.message,true);
    const err=$("dialog-body").querySelector(".dialog-error");
    if(err) err.textContent=e.message;
  }finally{busy=false;document.body.classList.remove("busy");render();}
}
function controls(){
  document.querySelectorAll("button").forEach(b=>{if(!b.classList.contains("close")) b.disabled=busy;});
  if(state) $("undo").disabled=busy||!state.history.length;
  document.querySelectorAll('[data-unavailable="true"]').forEach(b=>b.disabled=true);
}
function accept(data,requestLabel){
  if(data.state) state=data.state;
  proposal=data.proposal||null;
  strategy="stable";showCurrent=false;
  label=requestLabel||"Approved schedule changes";
  if(proposal){
    const a=proposal.alternatives;
    if(a.earliest.unscheduled<a.stable.unscheduled) strategy="earliest";
    $("dialog").close();
    render();
    $("preview").scrollIntoView({behavior:"smooth",block:"nearest"});
  }
}
function render(){
  if(!state)return;
  const alt=proposal?proposal.alternatives[strategy]:null;
  const viewing=!!proposal&&!showCurrent;
  const plan=viewing?alt.plan:state.plan;
  const monday=new Date(plan.week+"T00:00:00Z");
  const date=d=>new Date(monday.getTime()+d*86400000);
  const shortDate=d=>date(d).toLocaleDateString("en-US",{month:"short",day:"numeric",timeZone:"UTC"});
  $("week-label").textContent=shortDate(0)+" – "+shortDate(6);
  $("runtime").textContent=state.status.sprite?"Running on Fly.io Sprites":"Local workspace";
  const open=plan.items.filter(i=>i.kind==="task"&&!i.done);
  $("stat-tasks").textContent=open.length;
  $("stat-hours").textContent=+(open.filter(i=>i.day!==null).reduce((n,i)=>n+i.duration,0)/60).toFixed(1);
  $("stat-missing").textContent=open.filter(i=>i.day===null).length;
  $("cal-title").textContent=viewing?"Preview of your week":"Your week";
  $("cal-sub").textContent="UTC+8 · Click an event for details";

  $("preview").classList.toggle("hidden",!proposal);
  if(proposal){
    $("options").innerHTML=["stable","earliest"].map(k=>{
      const a=proposal.alternatives[k];
      return '<button class="option '+(strategy===k?"selected":"")+'" data-strategy="'+k+'" aria-pressed="'+(strategy===k)+'"><b>'+
        (k==="stable"?"Keep as much as possible":"Finish as early as possible")+'<span>'+(strategy===k?"✓ Selected":"Choose")+'</span></b><span>'+
        a.moved+' moved · '+a.unscheduled+' unscheduled · '+a.changes.length+' total changes</span></button>';
    }).join("");
    const warnings=[...proposal.warnings];
    for(const [id,reason] of Object.entries(alt.reasons)){
      const item=alt.plan.items.find(i=>i.id===id);
      if(item)warnings.push(item.title+": "+reason);
    }
    $("warnings").innerHTML=warnings.map(w=>'<div class="warning">⚠ '+esc(w)+'</div>').join("");
    let changes=alt.changes.map(c=>'<span class="change">'+esc(c.title)+" · "+esc(c.type==="removed"?"Removed":c.type==="added"?"Added · "+slot(c.after):slot(c.before)+" → "+slot(c.after))+'</span>');
    if(JSON.stringify(state.plan.prefs)!==JSON.stringify(alt.plan.prefs)){
      const p=alt.plan.prefs;
      changes.push('<span class="change">Preferences · '+clock(p.start)+'–'+clock(p.end)+' · '+esc(p.focus)+' focus · '+(p.weekend?"weekends on":"weekends off")+'</span>');
    }
    for(const m of alt.plan.memories) if(!state.plan.memories.includes(m))changes.push('<span class="change">Remember · '+esc(m)+'</span>');
    for(const m of state.plan.memories) if(!alt.plan.memories.includes(m))changes.push('<span class="change">Forget · '+esc(m)+'</span>');
    $("changes").innerHTML=changes.join("")||'<span class="change">No changes needed.</span>';
    $("show-current").textContent=showCurrent?"View preview":"View current week";
  }

  const count=($("weekend").checked||plan.prefs.weekend||plan.items.some(i=>i.day!==null&&i.day>=5))?7:5;
  const start=Math.min(540,plan.prefs.start,...plan.items.filter(i=>i.day!==null).map(i=>Math.floor(i.start/60)*60));
  const finish=Math.min(1440,Math.max(1200,plan.prefs.end,...plan.items.filter(i=>i.day!==null).map(i=>Math.ceil((i.start+i.duration)/60)*60)));
  const hour=64, y=m=>(m-start)/60*hour;
  const changed=new Set(viewing?alt.changes.map(c=>c.id):[]);
  const today=new Date(Date.now()+8*3600000).toISOString().slice(0,10);
  let head='<div></div>', body='<div class="times" style="height:'+y(finish)+'px">';
  for(let m=start;m<finish;m+=60)body+='<span class="time-label" style="top:'+(y(m)+(m===start?9:0))+'px">'+clock(m)+'</span>';
  body+='</div>';
  for(let d=0;d<count;d++){
    head+='<div class="day-head '+(date(d).toISOString().slice(0,10)===today?"today":"")+'"><span>'+days[d]+'</span><strong>'+date(d).getUTCDate()+'</strong></div>';
    body+='<div class="day" style="height:'+y(finish)+'px;--hour:'+hour+'px">';
    if(plan.prefs.lunch)body+='<div class="lunch" style="top:'+y(720)+'px;height:'+hour+'px">Lunch</div>';
    const items=plan.items.filter(i=>i.day===d).sort((a,b)=>a.start-b.start);
    // Place overlapping fixed events side by side.
    let groups=[],group=[],groupEnd=-1;
    for(const item of items){
      if(group.length&&item.start>=groupEnd){groups.push(group);group=[];}
      group.push(item);groupEnd=group.length===1?item.start+item.duration:Math.max(groupEnd,item.start+item.duration);
    }
    if(group.length)groups.push(group);
    for(const g of groups){
      const lanes=[];
      const assignments=g.map(item=>{
        let lane=lanes.findIndex(t=>t<=item.start);
        if(lane<0){lane=lanes.length;lanes.push(0);}
        lanes[lane]=item.start+item.duration;
        return lane;
      });
      g.forEach((item,n)=>{
        const width=100/lanes.length;
        body+='<button class="event '+esc(item.category)+(item.kind==="fixed"?" fixed":"")+(item.done?" done":"")+(changed.has(item.id)?" changed":"")+(item.duration<=30?" short":"")+
          '" data-event="'+esc(item.id)+'" title="'+esc(item.title+" · "+clock(item.start)+"–"+clock(item.start+item.duration))+
          '" style="top:'+(y(item.start)+2)+'px;height:'+(item.duration/60*hour-4)+'px;left:calc('+assignments[n]*width+'% + 4px);width:calc('+width+'% - 8px)">' +
          '<b>'+esc(item.title)+'</b><span>'+clock(item.start)+' – '+clock(item.start+item.duration)+'</span></button>';
      });
    }
    body+='</div>';
  }
  $("calendar").classList.toggle("seven",count===7);
  $("calendar").innerHTML='<div class="cal-head">'+head+'</div><div class="cal-body">'+body+'</div>';
  const missing=open.filter(i=>i.day===null);
  $("missing").innerHTML=missing.length?'<h3>Needs a home</h3>'+missing.map(i=>'<div class="missing-item"><span><b>'+esc(i.title)+'</b> · '+i.duration+' min · due '+days[Math.floor(i.deadline/1440)]+'</span><button class="small ghost" data-event="'+esc(i.id)+'">Details</button></div>').join(""):"";

  const p=state.plan.prefs;
  $("memories").innerHTML='<div class="memory-line"><span>Working hours</span><b>'+clock(p.start)+'–'+clock(p.end)+'</b></div>'+
    '<div class="memory-line"><span>Focus preference</span><b>'+esc(p.focus==="any"?"No preference":p.focus)+'</b></div>'+
    state.plan.memories.map((m,n)=>'<div class="memory-line"><span>'+esc(m)+'</span><button class="icon" data-forget="'+n+'" aria-label="Forget memory">×</button></div>').join("");
  $("history").innerHTML=state.history.length?state.history.slice(0,4).map(h=>'<div class="history-line"><div>'+esc(h.label)+'</div><span>'+esc(h.at.slice(11,16))+'</span></div>').join(""):'<p class="empty">Your changes will appear here after you approve them. You can undo any recent change.</p>';
  $("version").textContent="Version "+state.version;
  $("engine").textContent=state.status.engine==="gemini"?"AI connected through Sprites / Gemini":state.status.engine==="openrouter"?"AI connected through Sprites / OpenRouter":"Offline planner · rule-based commands";
  const initial='<div class="msg assistant"><div class="source">Tinsel</div>Life just moved your plans? Tell me what changed. I’ll try two new schedules, and you can choose one before anything is saved.</div>';
  $("chat").innerHTML=initial+state.chat.map(c=>'<div class="msg '+(c.role==="user"?"user":"assistant")+'">'+
    (c.role==="assistant"?'<div class="source">'+(["gemini","openrouter"].includes(c.engine)?"Tinsel · AI":"Tinsel · offline")+'</div>':'')+esc(c.content)+
    (c.trace&&c.trace.length?'<details class="trace"><summary>'+c.trace.length+' agent steps</summary>'+c.trace.map(t=>'<div>'+esc(t.detail)+'</div>').join("")+'</details>':'')+'</div>').join("")+
    (busy?'<div class="msg assistant muted">Working on it…</div>':'');
  $("chat").scrollTop=$("chat").scrollHeight;
  $("connectors").innerHTML=[...(state.status.connectors.includes("gemini")||!state.status.connectors.includes("openrouter")?["gemini"]:[]),...(state.status.connectors.includes("openrouter")?["openrouter"]:[]),"github","box"].map(c=>'<span class="pill '+(state.status.connectors.includes(c)?"on":"")+'">'+(state.status.connectors.includes(c)?"● ":"○ ")+({gemini:"Google Gemini",openrouter:"OpenRouter",github:"GitHub",box:"Box"}[c])+(state.status.connectors.includes(c)?" connected":" off")+'</span>').join("");
  controls();
}
function dialog(title,content){
  $("dialog-body").innerHTML='<div class="dialog-head"><h2>'+esc(title)+'</h2><button class="close small ghost" type="button" aria-label="Close">Close</button></div>'+content+'<p class="dialog-error" role="alert"></p>';
  $("dialog-body").querySelector(".close").onclick=()=>$("dialog").close();
  if(!$("dialog").open)$("dialog").showModal();
}
function preview(operations,l){
  return run(async()=>accept(await api("/api/preview",{operations}),l));
}
function send(message){
  message=message.trim();if(!message)return;
  return run(async()=>{
    const data=await api("/api/chat",{message});
    $("message").value="";
    accept(data,message.slice(0,100));
  });
}
function details(id){
  const plan=proposal&&!showCurrent?proposal.alternatives[strategy].plan:state.plan;
  const i=plan.items.find(x=>x.id===id);if(!i)return;
  const deps=i.depends.map(d=>plan.items.find(x=>x.id===d)?.title).filter(Boolean);
  dialog(i.title,'<p>'+(i.kind==="fixed"?"Fixed event":"Flexible task")+' · '+esc(slot(i.day===null?null:i))+' · '+i.duration+' minutes</p>'+
    (i.deadline!==null?'<p>Due '+days[Math.floor(i.deadline/1440)]+' at '+clock(i.deadline%1440)+' · '+["","Low","Normal","High"][i.priority]+' priority</p>':"")+
    (deps.length?'<p>After: '+esc(deps.join(", "))+'</p>':"")+
    '<div class="dialog-actions"><button class="danger" id="remove-item">Preview removal</button>'+
    (i.kind==="task"?'<button class="dark" id="complete-item">'+(i.done?"Mark unfinished":"Mark completed")+'</button>':"")+'</div>');
  $("remove-item").onclick=()=>preview([{op:"remove",item:id}],"Removed "+i.title);
  if($("complete-item"))$("complete-item").onclick=()=>preview([{op:"complete",item:id,toggle:true}],"Updated "+i.title);
}
function addTask(){
  dialog("Add a task",'<form id="add-form"><label class="field">Task<input name="title" required maxlength="120" placeholder="Prepare next week’s presentation"></label>'+
    '<div class="fields"><label class="field">Duration<select name="duration">'+[30,60,90,120,150,180,240,300,360,480].map(n=>'<option value="'+n+'" '+(n===60?"selected":"")+'>'+n/60+' h</option>').join("")+'</select></label>'+
    '<label class="field">Priority<select name="priority"><option value="1">Low</option><option value="2" selected>Normal</option><option value="3">High</option></select></label>'+
    '<label class="field">Due day<select name="due_day">'+days.map((d,n)=>'<option value="'+n+'" '+(n===4?"selected":"")+'>'+d+'</option>').join("")+'</select></label>'+
    '<label class="field">Due time<input type="time" name="due" value="18:00" required></label></div>'+
    '<label class="field">Category<select name="category"><option value="work">Work</option><option value="study">Study</option><option value="personal">Personal</option></select></label>'+
    '<label class="field">Must happen after<select name="depends"><option value="">Nothing</option>'+state.plan.items.map(i=>'<option value="'+esc(i.id)+'">'+esc(i.title)+(i.day!==null?" · "+days[i.day].slice(0,3):"")+'</option>').join("")+'</select></label>'+
    '<div class="dialog-actions"><button class="dark" type="submit">Find a time →</button></div></form>');
  $("add-form").onsubmit=e=>{
    e.preventDefault();const f=new FormData(e.target);
    preview([{op:"add_task",title:f.get("title"),duration:Number(f.get("duration")),priority:Number(f.get("priority")),due_day:Number(f.get("due_day")),due:f.get("due"),category:f.get("category"),depends:f.get("depends")?[f.get("depends")]:[]}],"Added "+f.get("title"));
  };
}
function editPrefs(){
  const p=state.plan.prefs;
  dialog("Working hours & preferences",'<form id="pref-form"><div class="fields"><label class="field">Start<input type="time" name="start" step="1800" required value="'+clock(p.start)+'"></label><label class="field">End<input type="time" name="end" step="1800" required value="'+clock(p.end)+'"></label></div>'+
   '<label class="field">Preferred focus time<select name="focus">'+["any","morning","afternoon"].map(x=>'<option '+(p.focus===x?"selected":"")+'>'+x+'</option>').join("")+'</select></label>'+
   '<label class="field check"><input type="checkbox" name="lunch" '+(p.lunch?"checked":"")+'> Protect lunch from 12:00 to 13:00</label>'+
   '<label class="field check"><input type="checkbox" name="weekend" '+(p.weekend?"checked":"")+'> Allow weekend tasks</label>'+
   '<label class="field">Something to remember<input name="memory" maxlength="240" placeholder="Keep Thursday free for family calls"></label>'+
   '<div class="dialog-actions"><button class="dark">Preview preferences</button></div></form>');
  $("pref-form").onsubmit=e=>{
    e.preventDefault();const f=e.target;
    const ops=[{op:"prefs",start:minutes(f.elements.start.value),end:minutes(f.elements.end.value),focus:f.elements.focus.value,lunch:f.elements.lunch.checked,weekend:f.elements.weekend.checked}];
    if(f.elements.memory.value.trim())ops.push({op:"remember",text:f.elements.memory.value.trim()});
    preview(ops,"Updated planning preferences");
  };
}
function importDialog(){
  const connected=state.status.connectors;
  dialog("Bring your plans into Tinsel",
   '<label class="field">Meeting notes or a to-do list<textarea name="doc" id="doc-text" rows="5" maxlength="5000" placeholder="Add: Read feedback, 1 hour, due Thursday;&#10;Block Friday 15:00-16:00 for a call"></textarea></label>'+
   '<input type="file" id="doc-file" accept=".txt,.md,text/plain,text/markdown">'+
   '<p>'+(["gemini","openrouter"].includes(state.status.engine)?"The connected AI will extract tasks and time blocks from your notes.":"Offline mode accepts one planning command per line, starting with Add, Block, Cancel, or Complete.")+'</p>'+
   '<div class="dialog-actions"><button class="small ghost" id="doc-sample">Use sample notes</button><button class="dark" id="doc-import">Preview import</button></div>'+
   '<hr><h3>Connected accounts</h3><p>Connected-account imports are restricted to the owner so a public demo cannot expose private files or repositories.</p>'+
   '<label class="field">Owner token<input type="password" id="owner-token" autocomplete="off" value="'+esc(owner)+'"></label>'+
   '<div class="fields"><div><label class="field">GitHub repository<input id="repo" placeholder="owner/repository"></label><button id="github-import" class="small ghost" '+(!connected.includes("github")?"disabled":"")+'>Import GitHub issues</button></div>'+
   '<div><label class="field">Box documents<select id="box-select"><option value="">Load Box files first</option></select></label><div class="actions"><button id="box-load" class="small ghost" '+(!connected.includes("box")?"disabled":"")+'>Load</button><button id="box-import" class="small ghost" '+(!connected.includes("box")?"disabled":"")+'>Import</button></div></div></div>');
  $("owner-token").oninput=e=>owner=e.target.value;
  $("doc-sample").onclick=()=>$("doc-text").value="# Project notes\n- Add: Collect user feedback, 1 hour, due Thursday, high\n- Add: Summarize feedback, 30 minutes, due Friday, after Collect user feedback\n- Block Friday 16:00-17:00 for holiday pickup";
  $("doc-file").onchange=async e=>{
    const f=e.target.files[0];if(!f)return;
    if(f.size>20000){toast("Choose a file smaller than 20 KB.",true);return;}
    $("doc-text").value=await f.text();
  };
  $("doc-import").onclick=()=>run(async()=>{
    const f=$("doc-file").files[0];
    accept(await api("/api/import-document",{source:"upload",name:f?f.name:"pasted notes",text:$("doc-text").value}),"Imported notes");
  });
  $("github-import").onclick=()=>run(async()=>{
    const data=await api("/api/github",{repo:$("repo").value.trim()});
    accept(data,"Imported GitHub issues");if(!data.proposal)toast(data.reply);
  });
  $("box-load").onclick=()=>run(async()=>{
    const data=await api("/api/box");
    $("box-select").innerHTML=data.files.length?data.files.map(f=>'<option value="'+esc(f.id)+'">'+esc(f.name)+'</option>').join(""):'<option value="">No text files found</option>';
  });
  $("box-import").onclick=()=>run(async()=>{
    if(!$("box-select").value)throw new Error("Load and select a Box file first.");
    accept(await api("/api/import-document",{source:"box",id:$("box-select").value}),"Imported Box document");
  });
  // Preserve connector availability after asynchronous rerenders.
  for(const [id,c] of [["github-import","github"],["box-load","box"],["box-import","box"]])$(id).dataset.unavailable=String(!connected.includes(c));
}
document.addEventListener("click",e=>{
 const b=e.target.closest("button");if(!b||b.disabled)return;
 if(b.dataset.event)details(b.dataset.event);
 else if(b.dataset.prompt)send(b.dataset.prompt);
 else if(b.dataset.strategy){strategy=b.dataset.strategy;showCurrent=false;render();}
 else if(b.dataset.forget!==undefined)preview([{op:"forget",text:state.plan.memories[Number(b.dataset.forget)]}],"Forgot a preference");
});
$("chat-form").onsubmit=e=>{e.preventDefault();send($("message").value);};
$("message").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();send($("message").value);}};
$("add").onclick=addTask;
$("prefs").onclick=editPrefs;
$("import").onclick=importDialog;
$("weekend").onchange=render;
$("show-current").onclick=()=>{showCurrent=!showCurrent;render();};
$("apply").onclick=()=>run(async()=>{
 const data=await api("/api/apply",{id:proposal.id,strategy,label});
 accept(data);toast("Plan saved. You can undo this at any time.");
});
$("discard").onclick=()=>run(async()=>{accept(await api("/api/discard",{id:proposal.id}));});
$("undo").onclick=()=>run(async()=>{accept(await api("/api/undo",{version:state.version}));toast("Previous plan restored.");});
$("reset").onclick=()=>run(async()=>{accept(await api("/api/reset",{}));toast("Sample week restored.");});
$("clear").onclick=()=>preview([{op:"clear"}],"Cleared calendar");
function setSweater(on){
 document.body.classList.toggle("sweater",on);
 $("sweater").setAttribute("aria-pressed",String(on));
 $("sweater").textContent=on?"✦ Classic mode":"☃ Sweater mode";
 try{localStorage.setItem("tinsel-sweater",on?"1":"0");}catch{}
}
$("sweater").onclick=()=>setSweater(!document.body.classList.contains("sweater"));
try{setSweater(localStorage.getItem("tinsel-sweater")==="1");}catch{}
run(async()=>{state=await api("/api/state");});
})();
