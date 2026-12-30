"use strict";
const report=JSON.parse(document.querySelector("#report-data").textContent);
const root=document.documentElement, main=document.querySelector("main");
const t=(zh,en)=>root.lang==="zh"?zh:en;
const nodes=new Map(report.nodes.map(n=>[n.id,n]));
let selected=report.findings[0]?.node||report.nodes[0]?.id, layer=0, severity="", issue=report.findings[0], step=0, run=report.runs[0];
function el(parent,tag,text,cls){
 const e=document.createElement(tag);
 if(text!=null)e.textContent=text;
 if(cls)e.className=cls;
 parent.append(e);return e;
}
function vector(parent,tag,attrs){
 const e=document.createElementNS("http://www.w3.org/2000/svg",tag);
 for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
 parent.append(e);return e;
}
function btn(parent,text,fn,active=false){
 const b=el(parent,"button",text,active?"active":"");b.onclick=fn;return b;
}
const div=(p,c)=>el(p,"div",null,c);
function heading(index,text){
 const row=div(main,"row");el(row,"h2",index+"  /  "+text,"push");return row;
}
function photo(parent,src){
 if(!/^(media\/shot-\d+\.png|data:image\/png;base64,[\w+/=]+)$/.test(src))return;
 const img=el(parent,"img");img.src=src;img.alt=t("现场截图","Screenshot");
 img.onclick=()=>{
  const modal=document.querySelector("dialog");modal.replaceChildren(img.cloneNode());modal.onclick=()=>modal.close();modal.showModal();
 };
}
function header(){
 if(report.title)document.title=report.title+" · Playtest Swarm";
 const h=el(main,"header");
 el(h,"strong",report.title?"◈  Playtest Swarm  ·  "+report.title:"◈  Playtest Swarm","push");
 el(h,"span",report.mode+" / "+report.brain+" · "+report.runs.length+t(" 局"," runs"),"tag");
 btn(h,"中文 / EN",()=>{root.lang=t("en","zh");draw()});
 btn(h,"◐ "+t("主题","Theme"),()=>{root.dataset.theme=root.dataset.theme==="command"?"editorial":"command"});
 btn(h,t("打印 / PDF","Print / PDF"),()=>window.print());
 for(const w of report.warnings)el(main,"p",w,"P1");
 const hero=el(main,"section",null,"hero"), box=div(hero,"row"), ring=div(box,"ring");
 const svg=vector(ring,"svg",{viewBox:"0 0 110 110"});
 for(const [stroke,n] of [["var(--line)",100],["var(--mint)",report.health]])vector(svg,"circle",{cx:55,cy:55,r:49,fill:"none",stroke,"stroke-width":8,pathLength:100,"stroke-dasharray":n+" 100",transform:"rotate(-90 55 55)"});
 el(ring,"span",report.health,"big");
 const label=div(box);el(label,"small",t("健康分","HEALTH"));el(label,"div",t("评级 ","Grade ")+report.grade,"big");
 const gauges=div(hero);
 for(const [i,key] of ["scenes","endings","choices"].entries()){
  const row=div(gauges,"row");el(row,"span",t(["场景覆盖","结局覆盖","选项覆盖"][i],["Scenes","Endings","Choices"][i]),"push");
  el(row,"b",report.coverage[key]+"%");
  const bar=el(gauges,"progress");bar.max=100;bar.value=report.coverage[key];
 }
 const stats=div(hero);el(stats,"small",t("问题分布","FINDINGS")+" / "+report.findings.length);
 const row=div(stats,"row");
 for(const k of ["P0","P1","P2","P3"]){const cell=div(row,k);el(cell,"div",report.counts[k]||0,"big");el(cell,"b",k)}
 el(stats,"small",report.mode==="Browser"?t("仅已观察的页面","Observed pages only"):"BFS · "+report.verification.states+t(" 个状态"," states"));
}
function graph(){
 const title=heading("01",t("探索与摩擦","Exploration & friction"));
 const tabs=div(title,"tabs");
 const wrap=div(main,"split"),map=el(wrap,"section",null,"map"),panel=el(wrap,"aside");
 function inspect(){
  const n=nodes.get(selected);panel.replaceChildren();if(!n)return;
  el(panel,"small",t("节点检查","NODE INSPECTOR"),"tag");el(panel,"h3",n.id);
  el(panel,"p",(n.ending?"⚑ ":"")+n.title);
  el(panel,"p",n.visits+t(" 次访问 · 困惑 "," visits · confusion ")+n.confusion+" · DNF "+n.quits);
  for(const [p,count] of Object.entries(n.personas))el(panel,"div",p+" × "+count);
  for(const bug of new Set(n.bugs))el(panel,"p",bug,"P0");
  for(const c of Object.values(n.choices))el(panel,"p",c.text+" → "+c.target+" × "+c.count);
  photo(panel,n.screenshot);
 }
 const adj=new Map([...nodes.keys()].map(id=>[id,[]]));
 for(const [a,b] of report.edges)if(nodes.has(b))adj.get(a)?.push(b);
 const depth=new Map(),cols=[];
 for(const id of [report.runs[0]?.steps[0]?.state,...nodes.keys()]){
  if(depth.has(id)||!nodes.has(id))continue;
  const q=[id];depth.set(id,0);
  for(const a of q){
   const x=depth.get(a);(cols[x]??=[]).push(a);
   for(const b of adj.get(a))if(!depth.has(b)){q.push(b);depth.set(b,x+1)}
  }
 }
 const pos=new Map(),height=Math.max(380,Math.max(...cols.map(c=>c.length))*86+72),width=cols.length*182+34;
 cols.forEach((c,i)=>c.forEach((id,j)=>pos.set(id,[18+i*182,(height-c.length*86)/2+j*86+22])));
 function paint(){
  map.replaceChildren();tabs.replaceChildren();
  t(["热力图","困惑度","Bug 定位"],["Heat","Friction","Issues"]).forEach((s,i)=>btn(tabs,s,()=>{layer=i;paint()},layer===i));
  const svg=vector(map,"svg",{width,height,viewBox:"0 0 "+width+" "+height});
  const marker=vector(vector(svg,"defs",{}),"marker",{id:"arrow",markerWidth:7,markerHeight:7,refX:6,refY:3,orient:"auto"});
  vector(marker,"path",{d:"M0 0L6 3L0 6",fill:"var(--dim)"});
  let lane=0;
  for(const [a,b,v] of report.edges){
   if(!pos.has(a)||!pos.has(b))continue;
   const [x,y]=pos.get(a),[u,w]=pos.get(b),h=10+(lane++%5)*5;
   const d=u>x?"M"+(x+144)+" "+(y+21)+" C"+(x+164)+" "+(y+21)+" "+(u-20)+" "+(w+21)+" "+u+" "+(w+21):
   a===b?"M"+(x+102)+" "+y+" c40 -34 62 -13 41 0":
   "M"+(x+144)+" "+(y+21)+" h16 V"+h+" H"+(u-14)+" V"+(w+21)+" H"+u;
   vector(svg,"path",{d,stroke:v?"var(--dim)":"var(--gold)",opacity:.65,fill:"none","stroke-dasharray":v?"none":"4 4","marker-end":"url(#arrow)"});
  }
  const peak=Math.max(1,...report.nodes.map(n=>n.visits));
  for(const [id,[x,y]] of pos){
   const n=nodes.get(id),g=vector(svg,"g",{tabindex:0,role:"button",transform:"translate("+x+","+y+")"});
   g.onclick=()=>{selected=id;inspect();paint()};g.onkeydown=e=>{if(e.key==="Enter")g.onclick()};
   vector(g,"title",{}).textContent=id;
   const color=layer===2?(n.bugs.length?"var(--red)":"var(--line)"):layer===1?"var(--gold)":"var(--mint)";
   vector(g,"rect",{width:144,height:42,rx:8,fill:"var(--card)",stroke:id===selected?"var(--ink)":n.confusion>=65?"var(--gold)":color,"stroke-width":id===selected?2.5:1});
   vector(g,"rect",{width:144,height:42,rx:8,fill:color,opacity:[n.visits/peak,n.confusion/100,Number(!!n.bugs.length)][layer]*.42});
   const icon=n.bugs.some(b=>b==="softlock"||b==="runtime_crash")?"☠ ":n.ending?"⚑ ":n.bugs.length?"⚠ ":"";
   vector(g,"text",{x:8,y:17}).textContent=(icon+id).slice(0,17);
   vector(g,"text",{x:8,y:34}).textContent="×"+n.visits+"  ◌ "+n.confusion+"  ! "+n.bugs.length;
  }
 }
 paint();inspect();
}
function workbench(){
 const title=heading("02",t("问题与复现","Findings & replay")),tabs=div(title,"tabs");
 const wrap=div(main,"split work"),list=div(wrap,"list"),panel=el(wrap,"article");
 function show(){
  panel.replaceChildren();if(!issue){el(panel,"p",t("无问题","No findings"));return}
  el(panel,"strong",issue.type+" / "+issue.node);el(panel,"p",issue.detail,"P1");
  const frames=issue.trace,f=frames[step],row=div(panel,"row");
  if(f){
   btn(row,"← "+t("上一步","Prev"),()=>{step--;show()}).disabled=!step;
   el(row,"code",(step+1)+" / "+frames.length);
   btn(row,t("下一步","Next")+" →",()=>{step++;show()}).disabled=step===frames.length-1;
   el(panel,"h3",f.state+" → "+(f.label||f.error||"◼"));
   el(panel,"p",f.inner_thought||f.text);el(panel,"pre",JSON.stringify(f.vars,null,2));photo(panel,f.screenshot);
  }else el(panel,"p",t("穷举完毕，无可执行路径。","Exhaustive search found no path."));
  const copy=btn(row,t("复制复现脚本","Copy repro"),async()=>{
   try{await navigator.clipboard.writeText(issue.repro_script);copy.textContent="✓"}
   catch{const area=el(panel,"textarea");area.value=issue.repro_script;area.select()}
  });
 }
 function filter(){
  tabs.replaceChildren();list.replaceChildren();
  const visible=report.findings.filter(i=>!severity||severity===i.severity);
  if(!visible.includes(issue)){issue=visible[0];step=0}
  for(const k of ["","P0","P1","P2","P3"])btn(tabs,k||t("全部","All"),()=>{severity=k;filter()},k===severity);
  for(const i of visible){
   const b=btn(list,"",()=>{issue=i;step=0;if(nodes.has(i.node)){selected=i.node;draw();}else filter()},i===issue);
   el(b,"b",i.severity+"  ",""+i.severity);el(b,"span",i.type);el(b,"div",i.node+" · "+i.detail.slice(0,55),"P3");
  }
  show();
 }
 filter();
}
function theatre(){
 heading("03",t("玩家剧场","Swarm theatre"));
 if(!run){el(main,"p",t("暂无试玩记录","No playtest runs"));return}
 const cards=div(main,"cards"),panel=el(main,"article");
 function show(){
  cards.replaceChildren();panel.replaceChildren();
  for(const id of new Set(report.runs.map(r=>r.persona))){
   const group=report.runs.filter(r=>r.persona===id);
   const b=btn(cards,"",()=>{run=group[0];show()},run.persona===id);
   el(b,"b",group[0].name);el(b,"p",group.length+t(" 局"," runs")+" · ⚑ "+new Set(group.flatMap(r=>r.endings)).size+" · DNF "+group.filter(r=>r.status==="DNF").length);
   const values=group.flatMap(r=>r.series);
   const svg=vector(b,"svg",{viewBox:"0 0 180 48",width:"100%"});
   vector(svg,"polyline",{points:values.map((v,i)=>i*180/Math.max(1,values.length-1)+","+(45-v*.42)).join(" "),stroke:"var(--gold)","stroke-width":2,fill:"none"});
  }
  const row=div(panel,"row");
  report.runs.filter(r=>r.persona===run.persona).forEach((r,i)=>btn(row,"#"+(i+1)+" "+r.status,()=>{run=r;show()},r===run));
  const log=div(panel,"list");
  run.steps.forEach((s,i)=>{el(log,"p",(i+1)+" · "+s.state+"   "+(s.inner_thought||s.error||s.text)+"  "+(s.issue_note||""));});
 }
 show();
}
function matrix(){
 heading("04",t("结局覆盖","Ending coverage"));
 const box=el(main,"section",null,"scroll"),table=el(box,"table"),tr=el(table,"tr");
 const ids=[...new Set(report.runs.map(r=>r.persona))];
 const pNames=new Map(report.runs.map(r=>[r.persona,r.name.split(" / ")[root.lang==="zh"?0:1]||r.persona]));
 for(const k of [t("结局","Ending"),t("状态","Status"),...ids.map(id=>pNames.get(id)||id)])el(tr,"th",k);
 for(const n of report.nodes.filter(n=>n.ending)){
  const row=el(table,"tr");el(row,"td",n.title);
  el(row,"td",n.visits?t("已解锁","Unlocked"):n.verified||!report.verification.complete?t("未发现","Undiscovered"):t("不可达","Unreachable"),n.visits?"tag":"P1");
  for(const id of ids)el(row,"td",n.personas[id]||"—");
 }
}
function draw(){main.replaceChildren();header();graph();workbench();theatre();matrix()}
draw();
