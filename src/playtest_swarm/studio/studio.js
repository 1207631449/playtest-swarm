"use strict";
const get=id=>document.getElementById(id);
async function api(path,body){
 get("status").textContent="处理中 / Working…";
 get("links").hidden=true;
 get("run").disabled=true;
 try{
  const r=await fetch("/api/"+path,body===undefined?{}:{method:"POST",body});
  if(!r.ok)throw Error();
  const data=await r.json();
  if(data.game!==undefined)get("game").textContent=data.game||"请选择游戏 / Select a game";
  if(data.personas&&!get("players").children.length){
   const details=data.persona_details||data.personas.map(id=>({id,name:id,goal:""}));
   for(const p of details){
    const label=document.createElement("label"),input=document.createElement("input");
    input.type="checkbox";input.checked=true;input.value=p.id;label.title=p.goal||p.name;
    label.append(input,document.createTextNode(p.name));get("players").append(label);
   }
  }
  get("links").hidden=!(data.summary||data.ready);
  get("status").textContent=data.summary?data.summary.grade+" · "+data.summary.health+"/100  "+data.summary.warnings.join(" "):"";
 }catch{get("status").textContent="请求失败，请检查游戏与设置 / Check game and settings"}
 finally{get("run").disabled=false}
}
get("demo").onclick=()=>api("load-demo","");
get("file").onchange=e=>{const f=e.target.files[0];if(f)api("upload-game?filename="+encodeURIComponent(f.name),f)};
const dz=get("dropzone");
if(dz){
 dz.ondragover=e=>{e.preventDefault();dz.classList.add("dragover")};
 dz.ondragleave=()=>dz.classList.remove("dragover");
 dz.ondrop=e=>{e.preventDefault();dz.classList.remove("dragover");const f=e.dataTransfer?.files?.[0];if(f)api("upload-game?filename="+encodeURIComponent(f.name),f)};
}
get("run").onclick=()=>{
 const personas=Array.from(document.querySelectorAll("input:checked"),x=>x.value);
 if(!personas.length){get("status").textContent="请选择玩家 / Select a persona";return}
 api("run",JSON.stringify({personas,runs_per_persona:+get("runs").value,max_steps:+get("steps").value,lang:get("lang").value,theme:get("theme").value,llm_provider:get("provider").value,llm_api_key:get("key").value,llm_model:get("model").value,llm_base_url:get("base").value}));
 get("key").value="";
};
api("state");
