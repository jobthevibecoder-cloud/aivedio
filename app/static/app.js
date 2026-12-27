const $ = id => document.getElementById(id);
let mode = "story", activeProject = null, history = [], poller = null, lastLog = "";
function toast(text){const n=$("toast");n.textContent=text;n.classList.add("show");setTimeout(()=>n.classList.remove("show"),3200)}
async function api(url,options={}){const r=await fetch(url,{headers:{"Content-Type":"application/json"},...options});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.detail||r.statusText);return d}
function log(text){const n=document.createElement("div");n.className="log";n.textContent=new Date().toLocaleTimeString()+"  "+text;$("logs").prepend(n);while($("logs").children.length>20)$("logs").lastElementChild.remove()}
async function status(){try{const [h,s]=await Promise.all([api("/api/health"),api("/api/settings")]);$("runtimeText").textContent="Connected · Kaggle";$("gpuText").textContent=h.engines.gpu.available?h.engines.gpu.name:"CPU runtime";$("gpuState").textContent=h.engines.gpu.available?"GPU ONLINE":"CPU MODE";$("blenderState").textContent=h.engines.blender?"AVAILABLE":"NOT INSTALLED";$("modelLabel").textContent="NVIDIA · "+s.model.split("/").pop();}catch(e){$("runtimeText").textContent="Connection issue";}}
async function projectList(){try{const list=await api("/api/projects");$("projectList").innerHTML="";if(!list.length){$("projectList").innerHTML="<small>Your productions will appear here.</small>";return}list.forEach(p=>{const b=document.createElement("div");b.className="project-item";b.textContent=p.title;b.onclick=()=>openProject(p.id);$("projectList").appendChild(b)})}catch(e){}}
function setMode(next){mode=next;document.querySelectorAll(".tab").forEach(b=>b.classList.toggle("active",b.dataset.mode===next));$("trends").classList.toggle("hidden",next!=="idea");$("story").classList.toggle("hidden",next==="idea");$("briefLabel").textContent=next==="idea"?"SELECT A TREND OR WRITE YOUR OWN PREMISE":"TELL US YOUR STORY";$("pageHeading").textContent=next==="idea"?"Discover your next story.":"What are we making today?"}
function switchToBrief(){activeProject=null;$("welcome").classList.remove("hidden");document.querySelector(".tabs").classList.remove("hidden");$("brief").classList.remove("hidden");$("fields").classList.remove("hidden");$("briefActions").classList.remove("hidden");$("production").classList.add("hidden");$("crumb").textContent="NEW PRODUCTION";$("pageHeading").textContent="What are we making today?"}
function showProject(){ $("welcome").classList.add("hidden");document.querySelector(".tabs").classList.add("hidden");$("brief").classList.add("hidden");$("fields").classList.add("hidden");$("briefActions").classList.add("hidden");$("production").classList.remove("hidden");$("crumb").textContent=(activeProject.title||"PRODUCTION").toUpperCase();$("pageHeading").textContent="Production workspace";drawProject()}
async function openProject(id){try{activeProject=await api("/api/projects/"+id);showProject()}catch(e){toast(e.message)}}
function drawProject(){if(!activeProject)return;const p=activeProject,plan=p.plan||{};$("projectTitle").textContent=plan.title||p.title;$("premise").textContent=plan.logline||p.story;$("chips").innerHTML="";[p.episode_count+" episodes",p.genre,p.visual_style,p.language,p.aspect_ratio].forEach(x=>{const n=document.createElement("span");n.className="chip";n.textContent=x;$("chips").appendChild(n)});$("episodes").innerHTML="";(plan.episodes||[]).forEach(ep=>{const card=document.createElement("div");card.className="episode";const tag=document.createElement("small");tag.textContent="EPISODE "+String(ep.number).padStart(2,"0")+" · OUTLINE";const title=document.createElement("h4");title.textContent=ep.title;const summary=document.createElement("p");summary.textContent=ep.summary||ep.logline||"";const actions=document.createElement("div");actions.className="episode-actions";const draft=document.createElement("button");draft.textContent="Write screenplay";draft.onclick=()=>startDraft(ep.number);actions.appendChild(draft);const done=(p.episodes||[]).find(x=>x.number===ep.number&&x.status==="scripted");if(done){const render=document.createElement("button");render.className="alt";render.textContent="Render Blender previs";render.onclick=()=>startPrevis(ep.number);actions.appendChild(render);const view=document.createElement("button");view.className="alt";view.textContent="Download script";view.onclick=()=>downloadScript(ep.number);actions.appendChild(view)}card.append(tag,title,summary,actions);$("episodes").appendChild(card)});if(!(plan.episodes||[]).length)$("episodes").textContent="The episode outline appears here when series planning completes.";$("cast").innerHTML="";(plan.characters||[]).forEach(c=>addAsset("cast",c.name,c.role||c.visual_description));$("locations").innerHTML="";(plan.locations||[]).forEach(c=>addAsset("locations",c.name,c.description));renderLatestPreview();drawSceneStudio()}
function renderLatestPreview(){
 const area=$("previewArea");if(!area||!activeProject)return;
 area.innerHTML="";
 const previews=activeProject.previews||[];
 const latest=previews[previews.length-1];
 if(!latest){area.innerHTML='<div class="preview-empty">Your Blender episode previews will appear here after rendering.</div>';return}
 const title=document.createElement("div");title.className="preview-caption";title.textContent="EPISODE "+String(latest.episode_number).padStart(2,"0")+" · BLENDER PREVIS";
 const video=document.createElement("video");video.controls=true;video.preload="metadata";video.playsInline=true;video.src=latest.media_url;
 const info=document.createElement("small");info.textContent=(latest.clips||0)+" shots · "+Math.max(1,Math.round((latest.size_bytes||0)/1024/1024))+" MB";
 area.append(title,video,info);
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
async function createPlan(){const story=$("story").value.trim();if(!story)return toast("Add your story or idea first.");$("createBtn").disabled=true;try{const p=await api("/api/projects",{method:"POST",body:JSON.stringify({title:$("title").value.trim()||"Untitled production",mode,story,genre:$("genre").value,visual_style:$("style").value,language:$("language").value,episode_count:Number($("episodeCount").value),target_minutes:Number($("minutes").value),aspect_ratio:$("aspect").value})});activeProject=p;showProject();await projectList();const job=await api("/api/projects/"+p.id+"/plan",{method:"POST"});watch(job.id);log("Series planning queued.");toast("Producer is developing the series.");}catch(e){toast(e.message)}finally{$("createBtn").disabled=false}}
async function startDraft(n){try{const j=await api("/api/projects/"+activeProject.id+"/episodes/"+n+"/draft",{method:"POST"});watch(j.id);log("Episode "+n+" screenplay queued.");toast("Drafting episode "+n+".")}catch(e){toast(e.message)}}
async function startPrevis(n){try{const j=await api("/api/projects/"+activeProject.id+"/episodes/"+n+"/previs",{method:"POST"});watch(j.id);log("Blender previs queued for episode "+n+".");toast("Blender is rendering on Kaggle cloud compute.")}catch(e){toast(e.message)}}
async function downloadScript(n){try{const ep=await api("/api/projects/"+activeProject.id+"/episodes/"+n);const lines=[];(ep.scenes||[]).forEach(s=>{lines.push(s.slugline||"SCENE",s.action||"");(s.dialogue||[]).forEach(d=>lines.push(d.character+": "+d.line));lines.push("")});const url=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/plain"}));const a=document.createElement("a");a.href=url;a.download="episode-"+n+"-screenplay.txt";a.click();URL.revokeObjectURL(url)}catch(e){toast(e.message)}}
function watch(id){if(poller)clearInterval(poller);$("progressTitle").textContent="Production in progress";$("logState").textContent="JOB RUNNING";poller=setInterval(async()=>{try{const j=await api("/api/jobs/"+id);$("progressTitle").textContent=j.stage||"Working";$("progressSub").textContent=j.error||j.kind.replaceAll("_"," ")+" · "+j.status;$("bar").style.width=(j.progress||0)+"%";$("percent").textContent=(j.progress||0)+"%";const steps=[...document.querySelectorAll(".step")];const activeIndex=j.kind==="previs"?3:j.kind==="scene_build"?1:0;const doneCount=j.kind==="scene_build"?2:3;steps.forEach((x,i)=>{x.classList.toggle("done",j.status==="completed"&&i<doneCount);x.classList.toggle("active",j.status==="running"&&i===activeIndex);x.querySelector("strong").textContent=j.status==="completed"&&i<doneCount?"DONE":j.status==="running"&&i===activeIndex?"ACTIVE":"WAITING"});const last=(j.logs||[]).slice(-1)[0];if(last&&last.message!==lastLog){lastLog=last.message;log(last.message)}if(j.status==="completed"||j.status==="failed"){clearInterval(poller);poller=null;$("logState").textContent=j.status.toUpperCase();toast(j.status==="completed"?"Production stage completed.":j.error||"Job failed.");if(activeProject){activeProject=await api("/api/projects/"+activeProject.id);drawProject()}projectList()}}catch(e){clearInterval(poller);poller=null;toast(e.message)}},1600)}
function downloadProject(){if(activeProject)window.location.href="/api/projects/"+activeProject.id+"/download"}
function addMessage(role,text){const n=document.createElement("div");n.className="bubble "+role;n.textContent=text;$("messages").appendChild(n);$("messages").scrollTop=$("messages").scrollHeight}
async function sendChat(){const text=$("chatInput").value.trim();if(!text)return;$("chatInput").value="";addMessage("user",text);$("send").disabled=true;try{const result=await api("/api/chat",{method:"POST",body:JSON.stringify({project_id:activeProject?.id||null,message:text,history})});addMessage("assistant",result.reply);if(result.jobs?.length){watch(result.jobs[0].id);log("Producer queued "+result.jobs.length+" production job(s).")}history.push({role:"user",content:text},{role:"assistant",content:result.reply});history=history.slice(-12)}catch(e){addMessage("assistant","I could not complete that request: "+e.message)}finally{$("send").disabled=false}}
async function refreshTrends(){$("trendItems").textContent="Fetching current story signals…";$("trendRefresh").disabled=true;try{const data=await api("/api/trends?geo=KE");$("trendItems").innerHTML="";data.items.forEach(item=>{const b=document.createElement("button");b.textContent=item.title;b.title=item.published||"";b.onclick=()=>{$("story").value="Develop an original "+$("genre").value.toLowerCase()+" short drama inspired by this current topic: "+item.title+". Create fictional characters, a fresh premise and an emotionally engaging episode arc. Do not copy any article or existing film."; $("count").textContent=$("story").value.length+" / 12,000";toast("Trend selected. Build an original fictional story from it.")};$("trendItems").appendChild(b)});log("Loaded "+data.items.length+" Google Trends signals.");}catch(e){$("trendItems").textContent=e.message}finally{$("trendRefresh").disabled=false}}
$("downloadProject")?.addEventListener("click",downloadProject);$("createBtn").onclick=createPlan;$("send").onclick=sendChat;$("chatInput").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();sendChat()}});$("story").addEventListener("input",()=>$("count").textContent=$("story").value.length+" / 12,000");$("newBtn").onclick=switchToBrief;$("newBrief").onclick=switchToBrief;$("refreshBtn").onclick=status;$("projectRefresh").onclick=()=>activeProject&&openProject(activeProject.id);$("trendRefresh").onclick=refreshTrends;document.querySelectorAll(".tab").forEach(b=>b.onclick=()=>setMode(b.dataset.mode));status();projectList();
