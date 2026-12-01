"use strict";

const $=id=>document.getElementById(id);

const stages=[
["Repository","Register and inspect the source repository."],
["Snapshot","Fingerprint source content and identify snapshot omissions."],
["Index","Build lexical and semantic knowledge indexes."],
["Security","Inspect dependencies, credentials and source vulnerabilities."],
["Validation","Execute explicitly approved isolated software validation."],
["Performance","Measure reference workload performance and detect regressions."],
["Evidence","Collect source citations, findings and validation records."],
["Release review","Verify artifact integrity and establish review readiness."]
];

const architecture=[
["Repository","Source inventory and Git context."],
["Intelligence","Local AI reasoning and semantic retrieval."],
["Engineering","Security inspection and software validation."],
["Governance","Release evidence and review boundaries."],
["Runtime","Local infrastructure and controlled delivery."]
];

const svg=$("diagram");
const NS="http://www.w3.org/2000/svg";

let mode="workflow",active=0,timer=null;

function S(tag,attrs,parent=svg){
 const e=document.createElementNS(NS,tag);
 for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
 parent.append(e);
 return e;
}

function text(x,y,value,size=13,parent=svg){
 const e=S("text",{x,y,"font-size":size,
 "text-anchor":"middle",fill:"#c0cdc7",
 "font-family":"Segoe UI,Arial"},parent);
 e.textContent=value;
 return e;
}

function stop(){
 clearInterval(timer);timer=null;
 $("play").textContent="Play";
}

function draw(){
 svg.replaceChildren();
 const data=mode==="workflow"?stages:architecture;
 const center=[350,295],radius=215;
 const group=S("g",{transform:
 `translate(350 295) scale(${$("zoom").value/100}) translate(-350 -295)`});

 for(let i=0;i<700;i+=25)
 S("path",{d:`M${i} 0V620`,stroke:"#ffffff08"},group);

 for(let i=0;i<620;i+=25)
 S("path",{d:`M0 ${i}H700`,stroke:"#ffffff08"},group);

 for(const r of [110,145,215,260])
 S("circle",{cx:350,cy:295,r,fill:"none",
 stroke:"#627a7040","stroke-dasharray":"3 6"},group);

 for(let i=0;i<72;i++){
 const a=i*Math.PI/36;
 S("line",{x1:350+252*Math.cos(a),
 y1:295+252*Math.sin(a),
 x2:350+260*Math.cos(a),
 y2:295+260*Math.sin(a),
 stroke:"#657b7166"},group);
 }

 S("circle",{cx:350,cy:295,r:101,fill:"#1b2726",
 stroke:"#637d71","stroke-width":1.3},group);
 S("circle",{cx:350,cy:295,r:91,fill:"none",
 stroke:"#43574f"},group);

 text(350,265,"CONTROL PLANE",10,group);
 text(350,303,"CHRONOS",25,group);
 text(350,326,"ENGINEERING INTELLIGENCE",8,group);

 const points=data.map((_,i)=>{
 const a=-Math.PI/2+i*Math.PI*2/data.length;
 return [center[0]+radius*Math.cos(a),
 center[1]+radius*Math.sin(a)];
 });

 points.forEach(([x,y],i)=>{
 S("line",{x1:350,y1:295,x2:x,y2:y,
 stroke:i===active?"#b5c9bf":"#43564e",
 "stroke-width":i===active?1.4:.7,
 "stroke-dasharray":"3 6"},group);

 if(mode==="workflow"&&i<points.length-1){
 const [nx,ny]=points[i+1];
 S("path",{d:`M${x} ${y} A215 215 0 0 1 ${nx} ${ny}`,
 fill:"none",stroke:i<active?"#b5c9bf":"#51655d",
 "stroke-width":i<active?2:1},group);
 }
 });

 points.forEach(([x,y],i)=>{
 const node=S("g",{class:"node",tabindex:0,
 role:"button","aria-label":data[i][0],
 "aria-pressed":String(i===active)},group);

 S("circle",{cx:x,cy:y,r:34,
 fill:i===active?"#516b60":"#172422",
 stroke:i===active?"#d5e4db":"#758b81",
 class:"node-ring"},node);

 S("circle",{cx:x,cy:y,r:26,fill:"none",
 stroke:"#91aa9d","stroke-width":.6},node);

 text(x,y+5,String(i+1).padStart(2,"0"),15,node);
 text(x,y+(i===0?-45:49),data[i][0],12,node);

 const select=()=>{stop();active=i;draw()};
 node.addEventListener("click",select);
 node.addEventListener("keydown",e=>{
 if(e.key==="Enter"||e.key===" "){
 e.preventDefault();select();
 }
 });
 });

 $("stage-number").textContent=
 `COMPONENT ${active+1} / ${data.length}`;
 $("stage-title").textContent=data[active][0];
 $("stage-description").textContent=data[active][1];
}

$("mode").onclick=()=>{
 stop();active=0;
 mode=mode==="workflow"?"architecture":"workflow";
 $("mode").textContent=mode==="workflow"?
 "Architecture":"Workflow";
 draw();
};

$("play").onclick=()=>{
 if(timer){stop();return}
 active=0;draw();$("play").textContent="Pause";
 timer=setInterval(()=>{
 const length=mode==="workflow"?stages.length:architecture.length;
 if(active>=length-1){stop();return}
 active++;draw();
 },1600);
};

$("reset").onclick=()=>{
 stop();active=0;$("zoom").value=100;draw()
};

$("zoom").oninput=draw;
draw();

function E(tag,value,parent,cls){
 const e=document.createElement(tag);
 if(value!==null&&value!==undefined)e.textContent=String(value);
 if(cls)e.className=cls;
 if(parent)parent.append(e);
 return e;
}

stages.forEach(([name,desc],i)=>{
 const row=E("div",null,$("discipline-list"),"discipline");
 E("small",String(i+1).padStart(2,"0"),row);
 E("strong",name,row);
 E("p",desc,row);
});

const views={
 Overview:null,
 Intelligence:null,
 Missions:null,
 Repository:null,
 Pipelines:"workflows",
 Security:"security",
 Changes:"remediation",
 Performance:null,
 Releases:"releases",
 Applications:"applications"
};

const keys=["workflows","security","remediation",
"releases","applications"];

let project="",view="Overview",data=null,generation=0,busy=false;
const histories=new Map();

async function api(path,payload){
 const response=await fetch(path,{
 signal:AbortSignal.timeout(30000),
 headers:{"Accept":"application/json",
 ...(payload?{"Content-Type":"application/json"}:{})},
 ...(payload?{method:"POST",body:JSON.stringify(payload)}:{})
 });
 const result=await response.json();
 if(!response.ok)throw Error(result.error||`HTTP ${response.status}`);
 return result;
}

function connection(value){
 $("connection").textContent=value;
}

async function refresh(){
 const current=++generation,p=project;
 data=null;connection("Loading repository evidence");
 render();

 try{
 const result=await api("/api/v2/workspace?project_id="+
 encodeURIComponent(p));

 if(current!==generation)return;

 if(result.project_id!==p||
 !keys.every(k=>Array.isArray(result[k])))
 throw Error("Repository context mismatch");

 data=result;
 connection("Connected / historical engineering evidence");
 render();
 }catch(error){
 if(current===generation){
 connection("Unavailable: "+error.message);
 render();
 }
 }
}

async function enter(){
 stop();
 $("landing").hidden=true;
 $("workspace").hidden=false;

 connection("Connecting to CHRONOS");
 const current=++generation;

 try{
 const result=await api("/api/v2/workspace");
 if(current!==generation)return;
 const projects=(result.projects||[]).filter(
 p=>typeof p.id==="string"&&/^[a-f0-9]{16}$/.test(p.id));

 $("project").replaceChildren();

 for(const p of projects){
 const option=E("option",p.name||p.id,$("project"));
 option.value=p.id;
 }

 if(!projects.length)throw Error("No registered projects");

 project=projects[0].id;
 $("project").value=project;
 await refresh();

 }catch(error){connection(error.message)}
}

$("enter").onclick=enter;
$("launch").onclick=enter;

$("home").onclick=()=>{
 stop();$("workspace").hidden=true;
 $("landing").hidden=false;window.scrollTo(0,0)
};

$("project").onchange=()=>{
 project=$("project").value;refresh()
};

$("refresh").onclick=()=>project?refresh():enter();

for(const name of Object.keys(views)){
 const button=E("button",name,$("navigation"));
 button.dataset.view=name;
 button.onclick=()=>{view=name;render()};
}

function records(key,area){
 const search=E("input",null,area,"search");
 search.placeholder="Search engineering records";
 search.setAttribute("aria-label","Search records");
 const list=E("div",null,area);

 function show(){
 list.replaceChildren();
 const rows=data[key].filter(r=>
 JSON.stringify(r).toLowerCase().includes(search.value.toLowerCase()));

 if(!rows.length)E("p","No matching records.",list);

 for(const r of rows){
 const detail=E("details",null,list,"record");
 const id=r.workflow_id||r.scan_id||r.patch_id||
 r.release_id||r.application_id||r.id||"Record";

 E("summary",`${id} / ${r.status||"Status not recorded"}`,detail);

 for(const [k,v] of Object.entries(r)){
 if(v!==null&&typeof v!=="object")
 E("p",`${k.replaceAll("_"," ")}: ${v}`,detail);
 }

 const raw=E("details",null,detail);
 E("summary","Complete evidence",raw);
 E("pre",JSON.stringify(r,null,2),raw);
 }
 }

 search.oninput=show;show();
}

function chat(area){
 const p=project;
 E("p","Independent investigations. Answers are advisory.",area);

 for(const message of histories.get(p)||[]){
 E("h3",message.question,area);
 E("div",message.answer,area,"answer");

 if(message.evidence){
 const d=E("details",null,area,"record");
 E("summary","Investigation evidence",d);
 E("pre",JSON.stringify(message.evidence,null,2),d);
 }
 }

 const form=E("form",null,area);
 const input=E("textarea",null,form);
 input.placeholder="Investigate this repository...";
 input.maxLength=1000;
 input.required=true;

 const button=E("button",busy?"Investigating":"Investigate",form,"primary");
 button.disabled=busy;

 form.onsubmit=async event=>{
 event.preventDefault();
 const question=input.value.trim();

 if(!question||busy)return;
 busy=true;

 const message={question,answer:"Submitting investigation..."};
 if(!histories.has(p))histories.set(p,[]);
 histories.get(p).push(message);
 render();

 try{
 const j=await api("/api/v2/jobs",{
 action:"ask",project_id:p,question
 });

 if(!/^[a-f0-9]{32}$/.test(j.job_id))
 throw Error("Invalid job identifier");

 const start=Date.now();
 let complete=false;

 while(Date.now()-start<300000){
 const result=await api("/api/v2/jobs/"+j.job_id);

 if(result.deployment_authorized!==false)
 throw Error("Unexpected authorization state");

 if(result.status==="failed")
 throw Error(result.message||"Investigation failed");

 if(result.status==="completed"){
 const d=result.result?.data;

 if(d?.project_id!==p||d.authoritative!==false||
 typeof d.answer?.answer!=="string")
 throw Error("Investigation context mismatch");

 message.answer=d.answer.answer;
 message.evidence=d;complete=true;break;
 }

 message.answer="Investigation "+result.status;
 if(view==="Intelligence"&&project===p)render();
 await new Promise(r=>setTimeout(r,1200));
 }

 if(!complete)throw Error("Polling timed out; server job may remain active.");

 }catch(error){message.answer="Error: "+error.message}
 finally{
 busy=false;
 if(view==="Intelligence")render();
 }
 };
}

function render(){
 const area=$("content");
 area.replaceChildren();
 $("view-title").textContent=view;

 document.querySelectorAll("[data-view]").forEach(
 b=>b.classList.toggle("active",b.dataset.view===view));

 if(!data){
 E("p","Repository evidence is not loaded.",area);return;
 }

 if(view==="Intelligence"){
      window.renderPersistentIntelligence(
        area,project,api
      );
      return;
    }

 if(view==="Repository"){
   window.renderRepository(area,project,question=>{
     view="Intelligence";
     render();

     const input=area.querySelector("textarea");

     if(input){
       input.value=question;
       input.focus();
     }
   });

   return;
 }

 if(view==="Overview"){
 if(typeof window.renderObservatory==="function"){
   window.renderObservatory(area);
 }
 E("small","RECORDED ENGINEERING ACTIVITY / NOT LIVE TELEMETRY",area);

 const summary=E("div",null,area,"summary");

 keys.forEach(k=>{
 const item=E("div",null,summary);
 E("strong",data[k].length,item);
 E("small",k.toUpperCase(),item);
 });

 E("h2","Engineering activity",area);

 const events=keys.flatMap(k=>data[k].map(r=>({k,r})))
 .sort((a,b)=>String(b.r.created_at||"")
 .localeCompare(String(a.r.created_at||""))).slice(0,20);

 for(const {k,r} of events){
 const row=E("div",null,area,"record");
 E("strong",k.toUpperCase(),row);
 E("p",`${r.status||"Recorded"} / ${r.created_at||"Date unavailable"}`,row);
 }
 return;
 }

 if(view==="Pipelines"){

   const context=project;

   window.renderPipeline(
     area,context,data,api,

     async()=>{
       if(project===context&&view==="Pipelines"){
         await refresh();
       }
     },

     question=>{
       if(project!==context)return;

       view="Intelligence";
       render();

       const input=area.querySelector("textarea");

       if(input){
         input.value=question;
         input.focus();
       }
     }
   );

   return;
 }

 if(view==="Security"){

   const context=project;

   window.renderSecurity(
     area,context,

     question=>{
       if(project!==context)return;

       view="Intelligence";
       render();

       const input=area.querySelector("textarea");

       if(input){
         input.value=question;
         input.focus();
       }
     },

     ()=>{
       if(project!==context)return;

       view="Pipelines";
       render();
     }
   );

   return;
 }

 if(view==="Changes"){

   const context=project;

   window.renderRemediation(
     area,context,

     question=>{
       if(project!==context)return;

       view="Intelligence";
       render();

       const input=area.querySelector("textarea");

       if(input){
         input.value=question;
         input.focus();
       }
     },

     ()=>{
       if(project!==context)return;

       view="Security";
       render();
     }
   );

   return;
 }

 if(view==="Performance"){

   const context=project;

   window.renderPerformance(
     area,context,

     question=>{
       if(project!==context)return;

       view="Intelligence";
       render();

       const input=area.querySelector("textarea");

       if(input){
         input.value=question;
         input.focus();
       }
     }
   );

   return;
 }

 if(view==="Missions"){
      window.renderMissions(area,project,api);
      return;
    }

    if(view==="Releases"||view==="Applications"){

      const context=project;

      window.renderReleases(
        area,context,view,

        question=>{
          if(project!==context)return;

          view="Intelligence";
          render();

          const input=area.querySelector("textarea");

          if(input){
            input.value=question;
            input.focus();
          }
        }
      );

      return;
    }

    if(views[view])records(views[view],area);
}

render();
