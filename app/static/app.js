const $ = id => document.getElementById(id);
let mode = "story", activeProject = null, history = [], poller = null, activeWatchId = null, seenLogKeys = new Set();
function toast(text){const n=$("toast");n.textContent=text;n.classList.add("show");setTimeout(()=>n.classList.remove("show"),3200)}
async function api(url,options={}){const r=await fetch(url,{headers:{"Content-Type":"application/json"},...options});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.detail||r.statusText);return d}
function log(text,at=null){const area=$("logs");if(area.querySelector("p"))area.innerHTML="";const n=document.createElement("div");n.className="log";const stamp=document.createElement("span");stamp.className="log-time";stamp.textContent=(at?new Date(at):new Date()).toLocaleTimeString();const body=document.createElement("span");body.className="log-step";body.textContent=text;n.append(stamp,body);area.appendChild(n);while(area.children.length>100)area.firstElementChild.remove();area.scrollTop=area.scrollHeight}
async function status(){try{const [h,s]=await Promise.all([api("/api/health"),api("/api/settings")]);$("runtimeText").textContent="Connected · Kaggle";$("gpuText").textContent=h.engines.gpu.available?h.engines.gpu.name:"CPU runtime";$("gpuState").textContent=h.engines.gpu.available?"GPU ONLINE":"CPU MODE";$("blenderState").textContent=h.engines.blender?"AVAILABLE":"NOT INSTALLED";$("modelLabel").textContent="NVIDIA · "+s.model.split("/").pop();}catch(e){$("runtimeText").textContent="Connection issue";}}
async function projectList(){try{const list=await api("/api/projects");$("projectList").innerHTML="";if(!list.length){$("projectList").innerHTML="<small>Your productions will appear here.</small>";return}list.forEach(p=>{const b=document.createElement("div");b.className="project-item";b.textContent=p.title;b.onclick=()=>openProject(p.id);$("projectList").appendChild(b)})}catch(e){}}
function setMode(next){mode=next;document.querySelectorAll(".tab").forEach(b=>b.classList.toggle("active",b.dataset.mode===next));$("trends").classList.toggle("hidden",next!=="idea");$("story").classList.toggle("hidden",next==="idea");$("briefLabel").textContent=next==="idea"?"SELECT A TREND OR WRITE YOUR OWN PREMISE":"TELL US YOUR STORY";$("pageHeading").textContent=next==="idea"?"Discover your next story.":"What are we making today?"}
function switchToBrief(){activeProject=null;$("welcome").classList.remove("hidden");document.querySelector(".tabs").classList.remove("hidden");$("brief").classList.remove("hidden");$("fields").classList.remove("hidden");$("briefActions").classList.remove("hidden");$("production").classList.add("hidden");$("crumb").textContent="NEW PRODUCTION";$("pageHeading").textContent="What are we making today?"}
function showProject(){ $("welcome").classList.add("hidden");document.querySelector(".tabs").classList.add("hidden");$("brief").classList.add("hidden");$("fields").classList.add("hidden");$("briefActions").classList.add("hidden");$("production").classList.remove("hidden");$("crumb").textContent=(activeProject.title||"PRODUCTION").toUpperCase();$("pageHeading").textContent="Production workspace";drawProject()}
async function openProject(id){try{activeProject=await api("/api/projects/"+id);showProject()}catch(e){toast(e.message)}}
function drawProject(){if(!activeProject)return;const p=activeProject,plan=p.plan||{};$("projectTitle").textContent=plan.title||p.title;$("premise").textContent=plan.logline||p.story;$("chips").innerHTML="";[p.episode_count+" episodes",p.genre,p.visual_style,p.language,p.aspect_ratio].forEach(x=>{const n=document.createElement("span");n.className="chip";n.textContent=x;$("chips").appendChild(n)});$("episodes").innerHTML="";(plan.episodes||[]).forEach(ep=>{const card=document.createElement("div");card.className="episode";const status=(p.episodes||[]).find(x=>x.number===ep.number);const final=(p.final_videos||[]).find(x=>x.episode_number===ep.number);const tag=document.createElement("small");tag.textContent="EPISODE "+String(ep.number).padStart(2,"0")+" · "+String(status?.status||"OUTLINED").toUpperCase();const title=document.createElement("h4");title.textContent=ep.title;const summary=document.createElement("p");summary.textContent=ep.summary||ep.logline||"";const actions=document.createElement("div");actions.className="episode-actions";const produce=document.createElement("button");produce.textContent=final?"Rebuild episode":"Produce full episode";produce.onclick=()=>startEpisodeProduction(ep.number);actions.appendChild(produce);if(status?.status==="scripted"||final){const view=document.createElement("button");view.className="alt";view.textContent="Download script";view.onclick=()=>downloadScript(ep.number);actions.appendChild(view)}if(final){const link=document.createElement("a");link.href=final.media_url;link.textContent="Open final MP4";link.target="_blank";link.rel="noopener";link.className="episode-link";actions.appendChild(link)}card.append(tag,title,summary,actions);$("episodes").appendChild(card)});if(!(plan.episodes||[]).length)$("episodes").textContent="The episode outline appears here when series planning completes.";$("cast").innerHTML="";(plan.characters||[]).forEach(c=>addAsset("cast",c.name,c.role||c.visual_description));$("locations").innerHTML="";(plan.locations||[]).forEach(c=>addAsset("locations",c.name,c.description));renderLatestPreview();drawSceneStudio()}
function renderLatestPreview(){
 const area=$("previewArea");if(!area||!activeProject)return;
 area.innerHTML="";
 const finals=activeProject.final_videos||[];
 const latestFinal=finals[finals.length-1];
 const previews=activeProject.previews||[];
 const latest=previews[previews.length-1];
 const selected=latestFinal||latest;
 if(!selected){area.innerHTML='<div class="preview-empty">Your final animated episode appears here after full production completes.</div>';return}
 const isFinal=Boolean(latestFinal);
 const title=document.createElement("div");title.className="preview-caption";title.textContent="EPISODE "+String(selected.episode_number).padStart(2,"0")+" · "+(isFinal?"FINAL MASTER":"BLENDER PREVIS");
 const video=document.createElement("video");video.controls=true;video.preload="metadata";video.playsInline=true;video.src=selected.media_url;
 const info=document.createElement("small");info.textContent=isFinal?Math.round(selected.duration_seconds||0)+" seconds · "+(selected.speech_count||0)+" dialogue lines · "+Math.max(1,Math.round((selected.size_bytes||0)/1024/1024))+" MB":" "+(selected.clips||0)+" shots · "+Math.max(1,Math.round((selected.size_bytes||0)/1024/1024))+" MB";
 area.append(title,video,info);
 if(isFinal&&selected.captions_url){const captions=document.createElement("a");captions.href=selected.captions_url;captions.textContent="Download subtitles (.srt)";captions.target="_blank";captions.rel="noopener";area.appendChild(captions)}
}
function addAsset(id,title,description){const n=document.createElement("div");n.className="asset-item";n.textContent=title||"Asset";const s=document.createElement("small");s.textContent=description||"";n.appendChild(s);$(id).appendChild(n)}
function drawSceneStudio(){
 const gallery=$("sceneGallery"),library=$("assetLibrary");
 if(!gallery||!library||!activeProject)return;
 gallery.innerHTML="";library.innerHTML="";
 const scenes=activeProject.scene_builds||[];
 if(!scenes.length){
  const empty=document.createElement("div");empty.className="scene-empty";
  empty.textContent="No custom scenes yet. Ask the Producer: “Build a wooden dining table, a backpack and an electricity bill in a Nairobi apartment.”";
  gallery.appendChild(empty);
 }else{
  scenes.slice().reverse().forEach(scene=>{
   const card=document.createElement("article");card.className="scene-card";
   if(scene.preview_url&&scene.status==="completed"){
    const image=document.createElement("img");image.src=scene.preview_url;image.alt=scene.title||"Generated 3D scene";image.loading="lazy";card.appendChild(image);
   }else{
    const pending=document.createElement("div");pending.className="scene-pending";pending.textContent=scene.status==="completed"?"Preview unavailable":"BUILD "+String(scene.status||"QUEUED").toUpperCase();card.appendChild(pending);
   }
   const title=document.createElement("b");title.textContent=scene.title||"Untitled scene";
   const meta=document.createElement("small");meta.textContent=(scene.asset_count||0)+" assets · "+(scene.component_count||0)+" geometry parts · "+String(scene.status||"unknown");
   card.append(title,meta);
   if(scene.visual_review&&scene.visual_review.summary){const review=document.createElement("small");review.textContent="Visual review: "+scene.visual_review.summary;card.appendChild(review)}
   if(scene.error){const error=document.createElement("small");error.textContent="Build issue: "+scene.error;card.appendChild(error)}
   if(scene.blend_url&&scene.status==="completed"){
    const link=document.createElement("a");link.href=scene.blend_url;link.textContent="Open / download Blender scene";link.target="_blank";link.rel="noopener";card.appendChild(link);
   }
   gallery.appendChild(card);
  });
 }
 const items=activeProject.asset_library||[];
 if(!items.length){library.textContent="Reusable assets you create will be saved here for later scenes.";}
 else{
  items.slice().reverse().forEach(asset=>{
   const row=document.createElement("div");row.className="library-item";
   const name=document.createElement("b");name.textContent=asset.name||"3D asset";
   const desc=document.createElement("small");desc.textContent=asset.description||"Reusable scene asset";
   row.append(name,desc);library.appendChild(row);
  });
 }
}
async function startFullProduction(){if(!activeProject)return;const button=$("produceAll");if(button)button.disabled=true;try{const job=await api("/api/projects/"+activeProject.id+"/produce",{method:"POST"});watch(job.id);log("Full brief-to-video production queued.");toast("Full production queued.");}catch(e){if(button)button.disabled=false;toast(e.message)}}
async function createPlan(){const story=$("story").value.trim();if(!story)return toast("Add your story or idea first.");$("createBtn").disabled=true;try{const p=await api("/api/projects",{method:"POST",body:JSON.stringify({title:$("title").value.trim()||"Untitled production",mode,story,genre:$("genre").value,visual_style:$("style").value,language:$("language").value,episode_count:Number($("episodeCount").value),target_minutes:Number($("minutes").value),aspect_ratio:$("aspect").value})});activeProject=p;showProject();await projectList();await startFullProduction();}catch(e){toast(e.message)}finally{$("createBtn").disabled=false}}
async function startEpisodeProduction(n){if(!activeProject)return;try{const j=await api("/api/projects/"+activeProject.id+"/episodes/"+n+"/produce",{method:"POST"});watch(j.id);log("Full episode "+n+" production queued.");toast("Producing episode "+n+" from screenplay through final MP4.");}catch(e){toast(e.message)}}
async function startDraft(n){try{const j=await api("/api/projects/"+activeProject.id+"/episodes/"+n+"/draft",{method:"POST"});watch(j.id);log("Episode "+n+" screenplay queued.");toast("Drafting episode "+n+".")}catch(e){toast(e.message)}}
async function startPrevis(n){try{const j=await api("/api/projects/"+activeProject.id+"/episodes/"+n+"/previs",{method:"POST"});watch(j.id);log("Blender previs queued for episode "+n+".");toast("Blender is rendering on Kaggle cloud compute.")}catch(e){toast(e.message)}}
async function downloadScript(n){try{const ep=await api("/api/projects/"+activeProject.id+"/episodes/"+n);const lines=[];(ep.scenes||[]).forEach(s=>{lines.push(s.slugline||"SCENE",s.action||"");(s.dialogue||[]).forEach(d=>lines.push(d.character+": "+d.line));lines.push("")});const url=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/plain"}));const a=document.createElement("a");a.href=url;a.download="episode-"+n+"-screenplay.txt";a.click();URL.revokeObjectURL(url)}catch(e){toast(e.message)}}
function pipelineIndex(stage,kind){
 const s=String(stage||"").toLowerCase();
 if(kind==="scene_build"||kind==="previs")return 4;
 if(/final|master|export|ffmpeg|subtitle/.test(s))return 5;
 if(/blender|animation|render|scene build/.test(s))return 4;
 if(/voice|audio|sound|dialogue|foley/.test(s))return 3;
 if(/screen|script|storyboard/.test(s))return 2;
 if(/character|world|location|cast|environment/.test(s))return 1;
 return 0;
}
function watch(id){
 if(poller)clearInterval(poller);
 activeWatchId=id;seenLogKeys=new Set();
 $("progressTitle").textContent="Production in progress";
 $("progressSub").textContent="Connecting to the live production event stream…";
 $("logState").textContent="JOB RUNNING";
 poller=setInterval(async()=>{
  try{
   const j=await api("/api/jobs/"+id);
   $("progressTitle").textContent=j.stage||"Working";
   $("progressSub").textContent=j.detail||j.error||j.kind.replaceAll("_"," ")+" · "+j.status;
   $("bar").style.width=(j.progress||0)+"%";
   $("percent").textContent=(j.progress||0)+"%";
   const steps=[...document.querySelectorAll(".step")];
   const activeIndex=pipelineIndex(j.stage,j.kind);
   const doneCount=j.status==="completed"?steps.length:activeIndex;
   steps.forEach((x,i)=>{
    const done=i<doneCount;
    const active=j.status==="running"&&i===activeIndex;
    x.classList.toggle("done",done);
    x.classList.toggle("active",active);
    x.querySelector("strong").textContent=done?"DONE":active?"ACTIVE":"WAITING";
   });
   $("logState").textContent=(j.status||"running").toUpperCase()+" · LIVE";
   (j.logs||[]).forEach(event=>{
    const key=String(event.at||"")+"|"+String(event.message||"");
    if(!seenLogKeys.has(key)){seenLogKeys.add(key);log(event.message||"Production update",event.at)}
   });
   if(j.status==="completed"||j.status==="failed"){
    clearInterval(poller);poller=null;activeWatchId=null;
    $("logState").textContent=(j.status||"").toUpperCase();
    toast(j.status==="completed"?"Production stage completed.":j.error||"Job failed.");
    if(j.kind==="full_production"&&$("produceAll"))$("produceAll").disabled=false;
    if(activeProject){activeProject=await api("/api/projects/"+activeProject.id);drawProject()}
    projectList();
   }
  }catch(e){clearInterval(poller);poller=null;activeWatchId=null;toast(e.message)}
 },1500)
}
function downloadProject(){if(activeProject)window.location.href="/api/projects/"+activeProject.id+"/download"}
function addMessage(role,text){const n=document.createElement("div");n.className="bubble "+role;n.textContent=text;$("messages").appendChild(n);$("messages").scrollTop=$("messages").scrollHeight;return n}
async function sendChat(){
 const text=$("chatInput").value.trim();if(!text)return;
 $("chatInput").value="";addMessage("user",text);$("send").disabled=true;
 log("PRODUCER STEP 1 — Received your instruction. Reading the current production context and available tools.");
 const pending=addMessage("assistant","Reading your instruction and checking the current production context…");
 let waited=0;
 const heartbeat=setInterval(()=>{
  waited+=10;
  if(pending?.isConnected)pending.textContent="The Producer is waiting for the NVIDIA response ("+waited+"s). No new action has been queued yet.";
  log("PRODUCER WAIT — The request is still awaiting the remote model response. Kaggle CPU usage may remain low.");
 },10000);
 try{
  const result=await api("/api/chat",{method:"POST",body:JSON.stringify({project_id:activeProject?.id||null,message:text,history})});
  clearInterval(heartbeat);
  pending.textContent=result.reply||"Producer response received.";
  log("PRODUCER STEP 2 — Response received from the model.");
  if(result.jobs?.length){watch(result.jobs[0].id);log("PRODUCER STEP 3 — Queued "+result.jobs.length+" production job(s).")}
  else log("PRODUCER — No background production job was requested by this response.");
  history.push({role:"user",content:text},{role:"assistant",content:result.reply});history=history.slice(-12);
 }catch(e){clearInterval(heartbeat);pending.textContent="I could not complete that request: "+e.message;log("PRODUCER ERROR — "+e.message)}
 finally{$("send").disabled=false}
}
async function refreshTrends(){$("trendItems").textContent="Fetching current story signals…";$("trendRefresh").disabled=true;try{const data=await api("/api/trends?geo=KE");$("trendItems").innerHTML="";data.items.forEach(item=>{const b=document.createElement("button");b.textContent=item.title;b.title=item.published||"";b.onclick=()=>{$("story").value="Develop an original "+$("genre").value.toLowerCase()+" short drama inspired by this current topic: "+item.title+". Create fictional characters, a fresh premise and an emotionally engaging episode arc. Do not copy any article or existing film."; $("count").textContent=$("story").value.length+" / 12,000";toast("Trend selected. Build an original fictional story from it.")};$("trendItems").appendChild(b)});log("Loaded "+data.items.length+" Google Trends signals.");}catch(e){$("trendItems").textContent=e.message}finally{$("trendRefresh").disabled=false}}
$("downloadProject")?.addEventListener("click",downloadProject);$("createBtn").onclick=createPlan;$("produceAll")?.addEventListener("click",startFullProduction);$("send").onclick=sendChat;$("chatInput").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();sendChat()}});$("story").addEventListener("input",()=>$("count").textContent=$("story").value.length+" / 12,000");$("newBtn").onclick=switchToBrief;$("newBrief").onclick=switchToBrief;$("refreshBtn").onclick=status;$("projectRefresh").onclick=()=>activeProject&&openProject(activeProject.id);$("trendRefresh").onclick=refreshTrends;document.querySelectorAll(".tab").forEach(b=>b.onclick=()=>setMode(b.dataset.mode));status();projectList();
