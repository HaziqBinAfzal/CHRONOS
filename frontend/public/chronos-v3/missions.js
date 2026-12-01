"use strict";

(() => {

const missions=[
 {
   id:"repository",
   name:"Repository intelligence",
   description:"Investigate architecture, components and engineering boundaries.",
   action:"ask",
   question:"Analyze this repository's architecture, major components, execution flow and engineering boundaries. Cite source evidence."
 },
 {
   id:"security",
   name:"Security investigation",
   description:"Run source indexing and multi-engine security inspection.",
   action:"workflow",
   approval:false
 },
 {
   id:"assurance",
   name:"Engineering assurance",
   description:"Run the controlled workflow with isolated software validation explicitly authorized.",
   action:"workflow",
   approval:true
 },
 {
   id:"architecture",
   name:"Architecture investigation",
   description:"Investigate module relationships and system responsibilities.",
   action:"ask",
   question:"Explain the repository architecture, major module relationships, data flow and trust boundaries using current source citations."
 },
 {
   id:"release",
   name:"Release readiness investigation",
   description:"Investigate implemented release policies and authorization boundaries.",
   action:"ask",
   question:"Explain implemented release readiness checks, artifact integrity, security requirements and human approval boundaries. Do not infer current release eligibility without execution evidence."
 },
 {
   id:"custom",
   name:"Custom investigation",
   description:"Define an engineering question for local AI analysis.",
   action:"ask"
 }
];

const records=new Map();
let activeJob=false;

function E(tag,value,parent,cls){
 const node=document.createElement(tag);
 if(value!==null)node.textContent=String(value);
 if(cls)node.className=cls;
 parent.append(node);
 return node;
}

function list(project){
 if(!records.has(project))records.set(project,[]);
 return records.get(project);
}

function delay(ms){
 return new Promise(resolve=>setTimeout(resolve,ms));
}

async function execute(project,mission,question,api,update){

 if(activeJob)return;

 activeJob=true;

 const record={
   id:crypto.randomUUID(),
   mission:mission.name,
   project_id:project,
   created_at:new Date().toISOString(),
   status:"submitting",
   duration:0,
   deployment_authorized:false,
   evidence:null
 };

 list(project).unshift(record);

 const started=performance.now();

 update();

 try{

   const payload={
     action:mission.action,
     project_id:project
   };

   if(mission.action==="workflow"){
     payload.approve_execution=mission.approval===true;
   }else{
     payload.question=question;
   }

   const job=await api("/api/v2/jobs",payload);

   if(!/^[a-f0-9]{32}$/.test(job.job_id)){
     throw Error("Invalid job identifier");
   }

   record.job_id=job.job_id;

   const deadline=Date.now()+1800000;

   while(Date.now()<deadline){

     const result=await api(
       "/api/v2/jobs/"+record.job_id
     );

     if(result.deployment_authorized!==false){
       throw Error("Unexpected authorization state");
     }

     record.status=result.status;

     record.duration=(
       performance.now()-started
     )/1000;

     if(result.status==="failed"){
       throw Error(
         result.message||"Mission execution failed"
       );
     }

     if(result.status==="completed"){

       const evidence=result.result?.data;

       if(evidence?.project_id!==project){
         throw Error("Repository context mismatch");
       }

       if(mission.action==="workflow"){

         if(
           evidence.deployment_authorized!==false||
           evidence.release_authorized!==false||
           evidence.execution_approved!==
             (mission.approval===true)||
           !Array.isArray(evidence.stages)
         ){
           throw Error("Invalid workflow authorization evidence");
         }

         record.decision=evidence.status;

       }else{

         if(
           evidence.authoritative!==false||
           typeof evidence.answer?.answer!=="string"
         ){
           throw Error("Invalid advisory evidence");
         }

         record.decision=evidence.answer.status;
       }

       record.evidence=evidence;
       record.status="completed";

       return;
     }

     update();

     await delay(1500);
   }

   throw Error(
     "Monitoring timeout. Server operation may remain active."
   );

 }catch(error){

   record.status="error";
   record.error=error.message;

 }finally{

   activeJob=false;
   update();
 }
}

window.renderMissions=function(area,project,api){

 const panel=E("section",null,area,"mission-studio");

 E("small","CHRONOS / ENGINEERING ORCHESTRATION",panel);
 E("h2","Mission control.",panel);

 E("p",
   "Coordinate existing engineering capabilities. "+
   "No mission can authorize release or deployment.",
   panel
 );

 const layout=E("div",null,panel,"mission-layout");

 const visual=E("section",null,layout,"mission-visual");
 const control=E("section",null,layout,"mission-control");

 const svg=document.createElementNS(
   "http://www.w3.org/2000/svg","svg"
 );

 svg.setAttribute("viewBox","0 0 520 480");
 svg.setAttribute("aria-label","Engineering mission selector");

 visual.append(svg);

 let selected=missions[0];

 function S(tag,attributes,parent=svg){

   const node=document.createElementNS(
     "http://www.w3.org/2000/svg",tag
   );

   for(const [key,value] of Object.entries(attributes)){
     node.setAttribute(key,value);
   }

   parent.append(node);

   return node;
 }

 function T(x,y,value,size=11,parent=svg){

   const node=S("text",{
     x,y,
     fill:"#c0d1c7",
     "font-size":size,
     "text-anchor":"middle"
   },parent);

   node.textContent=value;
 }

 function graph(){

   svg.replaceChildren();

   for(const radius of [70,110,165,208]){

     S("circle",{
       cx:260,cy:235,r:radius,
       stroke:"#41564b",
       fill:"none",
       "stroke-dasharray":"2 6"
     });
   }

   for(let i=0;i<100;i++){

     const a=i*Math.PI/50;

     S("line",{
       x1:260+210*Math.cos(a),
       y1:235+210*Math.sin(a),
       x2:260+216*Math.cos(a),
       y2:235+216*Math.sin(a),
       stroke:"#687f72",
       "stroke-width":.6
     });
   }

   missions.forEach((mission,i)=>{

     const a=-Math.PI/2+i*Math.PI/3;
     const x=260+165*Math.cos(a);
     const y=235+165*Math.sin(a);

     S("line",{
       x1:260,y1:235,x2:x,y2:y,
       stroke:mission===selected?
         "#afc7b7":"#475b50",
       "stroke-dasharray":"3 5"
     });

     const group=S("g",{
       role:"button",
       tabindex:0,
       "aria-label":mission.name,
       "aria-pressed":String(mission===selected),
       class:"mission-node"
     });

     S("circle",{
       cx:x,cy:y,r:33,
       fill:mission===selected?
         "#405c4d":"#192722",
       stroke:"#92ae9d",
       "stroke-width":mission===selected?2:1
     },group);

     S("circle",{
       cx:x,cy:y,r:25,
       fill:"none",
       stroke:"#678777",
       "stroke-width":.6
     },group);

     T(x,y+4,String(i+1).padStart(2,"0"),13,group);

     T(
       x,y+(i===0?-42:46),
       mission.name.split(" ")[0],
       11,group
     );

     const choose=()=>{

       if(activeJob)return;

       selected=mission;
       graph();
       controls();
     };

     group.addEventListener("click",choose);

     group.addEventListener("keydown",event=>{
       if(event.key==="Enter"||event.key===" "){
         event.preventDefault();
         choose();
       }
     });
   });

   S("circle",{
     cx:260,cy:235,r:78,
     fill:"#1d3026",
     stroke:"#94b09e"
   });

   S("circle",{
     cx:260,cy:235,r:69,
     fill:"none",
     stroke:"#526f60"
   });

   T(260,213,"MISSION CONTROL",9);
   T(260,242,"CHRONOS",22);

   T(
     260,264,
     activeJob?"OPERATION ACTIVE":"READY",
     9
   );
 }

 const history=E("section",null,panel,"mission-history");

 function showHistory(){

   history.replaceChildren();

   E("small","MISSION EXECUTION RECORDS",history);
   E("h2","Engineering outcomes",history);

   for(const record of list(project)){

     const detail=E("details",null,history,"record");

     E("summary",
       record.mission+" / "+record.status,
       detail
     );

     E("p",
       "Elapsed: "+record.duration.toFixed(2)+" seconds",
       detail
     );

     E("p",
       "Decision: "+(record.decision||"Not established"),
       detail
     );

     if(record.error){

       E("p",record.error,detail,"mission-warning");
     }

     const evidence=record.evidence;

     if(evidence?.answer){

       E("div",
         evidence.answer.answer,
         detail,"mission-answer"
       );
     }

     if(Array.isArray(evidence?.stages)){

       for(const stage of evidence.stages){

         const row=E("div",null,detail,"mission-row");

         E("span",stage.name,row);
         E("small",stage.status,row);

         E("span",
           typeof stage.duration_seconds==="number"?
             stage.duration_seconds.toFixed(3)+"s":"—",
           row
         );
       }

       for(const reason of evidence.blocking_reasons||[]){

         E("p",reason,detail,"mission-warning");
       }
     }

     if(evidence){

       const raw=E("details",null,detail);

       E("summary","Complete engineering evidence",raw);

       E("pre",
         JSON.stringify(evidence,null,2),
         raw
       );

       const exportButton=E(
         "button","Export mission evidence",detail
       );

       exportButton.onclick=()=>{

         const blob=new Blob(
           [JSON.stringify(record,null,2)],
           {type:"application/json"}
         );

         const url=URL.createObjectURL(blob);

         const link=document.createElement("a");
         link.href=url;
         link.download="chronos-mission-"+record.id+".json";

         document.body.append(link);
         link.click();
         link.remove();

         setTimeout(()=>URL.revokeObjectURL(url),1000);
       };
     }

     E("small","DEPLOYMENT UNAUTHORIZED",detail);
   }

   if(!list(project).length){

     E("p","No missions executed in this browser session.",history);
   }
 }

 function controls(){

   control.replaceChildren();

   E("small","SELECTED MISSION",control);
   E("h3",selected.name,control);
   E("p",selected.description,control);

   const select=E("select",null,control);

   select.setAttribute("aria-label","Select engineering mission");

   for(const mission of missions){

     const option=E("option",mission.name,select);
     option.value=mission.id;
   }

   select.value=selected.id;
   select.disabled=activeJob;

   select.onchange=()=>{

     selected=missions.find(m=>m.id===select.value);
     graph();
     controls();
   };

   let input=null;
   let approval=null;

   if(selected.id==="custom"){

     input=E("textarea",null,control);
     input.placeholder="Define the engineering investigation...";
     input.maxLength=1000;
   }

   if(selected.approval===true){

     const label=E("label",null,control,"mission-approval");

     approval=E("input",null,label);
     approval.type="checkbox";

     E("span",
       "Authorize isolated software validation",
       label
     );
   }

   E("p",
     selected.approval===true?
       "Execution approval does not authorize deployment.":
       "No project software execution approval supplied.",
     control
   );

   const run=E(
     "button",
     activeJob?"Mission running":"Execute mission",
     control,"primary"
   );

   run.disabled=activeJob;

   run.onclick=()=>{

     const mission=selected;

     if(activeJob)return;

     if(mission.approval===true&&!approval.checked){

       alert("Explicit validation approval is required.");
       return;
     }

     if(mission.approval===true&&!confirm(
       "Authorize isolated project validation?"
     )){
       return;
     }

     const question=mission.question||input?.value.trim();

     if(mission.action==="ask"&&!question){

       alert("Enter an engineering investigation.");
       return;
     }

     execute(
       project,mission,question,api,
       ()=>{
         if(panel.isConnected){
           graph();
           controls();
           showHistory();
         }
       }
     );
   };
 }

 graph();
 controls();
 showHistory();

 const watcher=setInterval(()=>{

   if(!panel.isConnected){

     clearInterval(watcher);
     return;
   }

   const run=control.querySelector(".primary");

   if(run){
     run.disabled=activeJob;
     run.textContent=activeJob?
       "Mission running":"Execute mission";
   }

 },1000);
};

})();
