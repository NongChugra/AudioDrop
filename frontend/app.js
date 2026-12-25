"use strict";
const $ = id => document.getElementById(id);
const icons = {
  help:'<circle cx="12" cy="12" r="9"/><path d="M9.4 9a2.7 2.7 0 1 1 4.1 2.3c-1 .6-1.5 1-1.5 2M12 16.5v.1"/>',
  youtube:'<rect x="1" y="4.5" width="22" height="15" rx="5" fill="currentColor" stroke="none"/><path d="M10 9v6l5-3z" stroke="white" fill="white"/>',
  upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
  link:'<path d="M10 14l4-4m-6 1-3 3a4 4 0 1 0 6 6l3-3M10 7l3-3a4 4 0 1 1 6 6l-3 3"/>',
  paste:'<rect x="5" y="5" width="14" height="16" rx="2"/><rect x="9" y="2" width="6" height="5" rx="1" fill="white"/>',
  music:'<path d="M9 17V6l12-3v11M9 10l12-3"/><ellipse cx="6" cy="18" rx="3" ry="2.5"/><ellipse cx="18" cy="15" rx="3" ry="2.5"/>',
  down:'<path d="m6 9 6 6 6-6"/>',
  arrow:'<path d="M4 12h16m-6-6 6 6-6 6"/>',
  folder:'<path d="M3 7V5a1 1 0 0 1 1-1h5l2 3h9a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18"/>',
  wave:'<path d="M2 10v4m4-8v12m4-16v20m4-15v10m4-12v14m4-9v4"/>',
  shield:'<path d="M12 2 4 5v6q0 7 8 11 8-4 8-11V5zM9 12l2 2 4-5"/>',
  close:'<path d="m6 6 12 12M18 6 6 18"/>',
  download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
  play:'<path d="M7 4v16l13-8z" fill="currentColor" stroke="none"/>'
};
function icon(name) {
  return '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'+icons[name]+'</svg>';
}
document.querySelectorAll('[data-icon]').forEach(el => el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon)));
let local=false, selected=null, family=false;
function failure(message="") {
  $("error").hidden=!message;
  $("error").textContent=message;
}
async function call(path, data, raw=false) {
  const options=data===undefined ? {} : {method:"POST",headers:{"X-AudioDrop":"1","Content-Type":raw?"application/octet-stream":"application/json"},body:raw?data:JSON.stringify(data)};
  let res;
  try { res=await fetch("/api/"+path,options); }
  catch {throw Error("Cannot reach AudioDrop. Check the host PC and try again.");}
  const result=await res.json();
  if(!res.ok){
    if(res.status===401&&!$("login").open) $("login").showModal();
    throw Error(typeof result.detail==="string"?result.detail:"Check the input and try again.");
  }
  return result;
}
function mode(value) {
  local=value;
  $("linkTab").setAttribute("aria-pressed",!local);
  $("fileTab").setAttribute("aria-pressed",local);
  $("filePane").hidden=!local;
  $("linkPane").hidden=local;
  failure();
}
$("linkTab").onclick=()=>mode(false);
$("fileTab").onclick=()=>mode(true);
$("paste").onclick=async()=>{
  $("url").focus();
  try { $("url").value=(await navigator.clipboard.readText()).trim(); failure(); }
  catch {failure("Use your device’s Paste command in the link field.");}
};
$("url").oninput=()=>failure();
function choose(file){
  if(!file) return;
  selected=file;
  $("filename").textContent=file.name;
  failure(file.size>500*1024*1024?"Choose a file under 500 MB.":"");
}
$("file").onchange=event=>choose(event.target.files[0]);
$("drop").ondragover=e=>{ e.preventDefault(); $("drop").classList.add("drag"); };
$("drop").ondragleave=()=>$("drop").classList.remove("drag");
$("drop").ondrop=e=>{e.preventDefault(); $("drop").classList.remove("drag"); choose(e.dataTransfer.files[0]);};
function updateFormat(){
  const mp3=$("format").value==="mp3";
  $("quality").textContent=mp3?"192 kbps":"Source quality";
  $("convert").innerHTML=icon("arrow")+(mp3?"Convert to MP3":"Extract audio");
}
$("format").onchange=updateFormat;
function busy(active){
  $("converter").querySelectorAll("button,select,input").forEach(el=>el.disabled=active);
  $("progress").hidden=!active;
  if(active) $("convert").textContent="Processing…";
  else updateFormat();
}
function progress(text,value){
  $("message").textContent=text;
  $("progress").querySelector("progress").value=value;
}
$("converter").onsubmit=async e=>{
  e.preventDefault();
  const format=$("format").value, url=$("url").value.trim();
  if(local&&!selected) return failure("Choose an audio or video file first.");
  if(local&&selected.size>500*1024*1024) return failure("Choose a file under 500 MB.");
  if(!local&&!url) return failure("Paste a YouTube video link first.");
  failure(); busy(true);
  progress(local?"Sending file to AudioDrop…":"Checking link…",1);
  try{
    const job=local?await call("upload?"+new URLSearchParams({name:selected.name,format}),selected,true):await call("link",{url,format});
    while(true){
      const status=await call("jobs/"+job.id);
      if(status.state==="error") throw Error(status.message);
      if(status.state==="ready") break;
      progress(status.message+"…",status.percent);
      await new Promise(resolve=>setTimeout(resolve,600));
    }
    await historyList();
    $("url").value=""; $("file").value=""; selected=null;
    $("filename").textContent="Choose a file or drop it here";
    $("tracks").firstElementChild?.scrollIntoView({block:"nearest",behavior:"smooth"});
  }catch(err){failure(err.message);}
  finally{busy(false);}
};
async function historyList(){
  const items=await call("jobs");
  $("tracks").replaceChildren();
  $("empty").hidden=!!items.length;
  for(const item of items){
    const row=document.createElement("div");
    row.className="track";
    row.innerHTML='<button class="art" aria-label="Preview">'+icon("play")+'</button><div><strong></strong><p></p></div><a class="download" aria-label="Download">'+icon("download")+'Download</a>';
    const url="/api/files/"+item.id;
    row.querySelector("strong").textContent=item.name;
    const time=Math.round(item.duration);
    row.querySelector("p").textContent=[Math.floor(time/60)+":"+String(time%60).padStart(2,"0"),(item.size/1e6).toFixed(2)+" MB",family?"Ready":"Saved"].join(" · ");
    row.querySelector("a").href=url;
    row.querySelector("button").onclick=()=>{
      const active=document.querySelector("audio");
      if(active){active.pause(); active.remove(); if(active.closestRow===row) return;}
      const player=document.createElement("audio");
      player.closestRow=row;
      player.controls=true; player.src=url+"?preview=true";
      row.append(player);
      player.play().catch(()=>failure("Preview unavailable. Download this track to play it on your device."));
    };
    $("tracks").append(row);
  }
}
$("help").onclick=()=>$("info").showModal();
$("close").onclick=()=>$("info").close();
$("folder").onclick=()=>call("folder",{}).catch(e=>failure(e.message));
$("login").oncancel=e=>e.preventDefault();
$("unlock").onsubmit=async e=>{
  e.preventDefault();
  try{
    await call("unlock",{code:$("code").value});
    $("code").value=""; $("login").close(); failure();
    await historyList();
  }catch(err){$("loginError").textContent=err.message;}
};
$("stop").onclick=async()=>{
  if(!confirm("Stop the personal server? You can restart with start.bat.")) return;
  try {
    await call("stop",{});
    $("stop").hidden=true;
    $("mode").textContent="Offline";
    $("stopMessage").textContent="AudioDrop stopped. Close this tab and run start.bat to use it again.";
  } catch(e){ $("stopMessage").textContent=e.message; }
};
async function init(){
  const status=await call("status");
  family=status.family;
  $("stop").hidden=family;
  $("folder").hidden=family; $("expiry").hidden=!family;
  $("storage").textContent=family?"Download your tracks before the hour ends or the host closes AudioDrop. Other family sessions cannot see your tracks.":"Tracks save automatically to "+status.folder+". Download saves an additional copy through your browser.";
  if(family){
    $("mode").textContent="Family mode";
    $("privacy").textContent="Audio is processed on your family’s host PC.";
  }
  if(status.locked) $("login").showModal();
  else await historyList();
}
init().catch(e=>failure(e.message));
