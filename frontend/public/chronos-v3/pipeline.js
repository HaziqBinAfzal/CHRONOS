"use strict";

(() => {

 const states = new Map();
 let running = false;

 const standardStages = [
   "repository-discovery",
   "source-index",
   "semantic-index",
   "security-assessment",
   "validation-planning",
   "software-validation",
   "source-integrity"
 ];

 function E(tag,value,parent,cls){
   const node=document.createElement(tag);
   if(value!==null)node.textContent=String(value);
   if(cls)node.className=cls;
   parent.append(node);
   return node;
 }

 function human(value){
   return String(value||"Unknown")
     .replaceAll("-"," ")
     .replaceAll("_"," ");
 }

 function state(project){
   if(!states.has(project)){
     states.set(project,{
       job:null,
       status:"idle",
       report:null,
       elapsed:0,
       error:"",
       approval:false
     });
   }

   return states.get(project);
 }

 function formatTime(value){
   return typeof value==="number"
     ? value.toFixed(2)+"s"
     : "—";
 }

 function color(status){
   return ({
     completed:"#9cbdab",
     passed:"#9cbdab",
     failed:"#d49a95",
     blocked:"#d49a95",
     skipped:"#b8aa84",
     running:"#b0c5e1",
     queued:"#a8aaa8"
   })[status]||"#64756d";
 }

 async function execute(project,approval,api,update,refresh){

   if(running)return;

   running=true;

   const record=state(project);
   const started=performance.now();

   Object.assign(record,{
     job:null,
     status:"submitting",
     elapsed:0,
     error:"",
     report:null,
     approval
   });

   update();

   try{

     const submitted=await api("/api/v2/jobs",{
       action:"workflow",
       project_id:project,
       approve_execution:approval
     });

     if(!/^[a-f0-9]{32}$/.test(submitted.job_id)){
       throw Error("Invalid workflow job identifier");
     }

     record.job=submitted.job_id;

     const deadline=Date.now()+1800000;

     while(Date.now()<deadline){

       const result=await api(
         "/api/v2/jobs/"+record.job
       );

       if(result.deployment_authorized!==false){
         throw Error("Unexpected deployment authorization");
       }

       record.status=result.status;

       record.elapsed=(
         performance.now()-started
       )/1000;

       if(result.status==="failed"){
         throw Error(
           result.message||"Workflow operation failed"
         );
       }

       if(result.status==="completed"){

         const report=result.result?.data;

         if(
           report?.project_id!==project||
           !Array.isArray(report.stages)||
           report.deployment_authorized!==false||
           report.release_authorized!==false
         ){
           throw Error("Invalid workflow evidence");
         }

         if(report.execution_approved!==approval){
           throw Error("Execution approval mismatch");
         }

         record.report=report;
         record.status="completed";

         update();
         await refresh();

         return;
       }

       update();

       await new Promise(
         resolve=>setTimeout(resolve,1500)
       );
     }

     throw Error(
       "Monitoring timeout. The server job may still be running."
     );

   }catch(error){

     record.status="monitoring-error";
     record.error=error.message;

   }finally{

     running=false;
     update();
   }
 }

 window.renderPipeline=function(
   area,project,workspace,api,refresh,investigate
 ){

   const panel=E("section",null,area,"pipeline-studio");
   const current=state(project);

   const header=E("div",null,panel,"pipe-heading");
   const title=E("div",null,header);

   E("small","ENGINEERING / EXECUTION CONTROL",title);
   E("h2","Pipeline studio",title);

   const activity=E("small","",header,"pipe-activity");

   const toolbar=E("div",null,panel,"pipe-toolbar");

   const approvalLabel=E("label",null,toolbar);

   const approval=E("input",null,approvalLabel);
   approval.type="checkbox";
   approval.checked=false;

   E("span",
     "Authorize isolated software validation",
     approvalLabel
   );

   const run=E("button","Run inspection",toolbar,"pipe-run");

   approval.onchange=()=>{
     run.textContent=approval.checked?
       "Run approved workflow":"Run inspection";
   };

   const notice=E("p",
     "Inspection runs repository analysis and security assessment. "+
     "Software validation requires explicit approval. "+
     "Neither mode authorizes release or deployment.",
     panel,"pipe-notice"
   );

   const layout=E("div",null,panel,"pipe-layout");
   const graph=E("section",null,layout,"pipe-graph");
   const inspector=E("section",null,layout,"pipe-inspector");

   const svg=document.createElementNS(
     "http://www.w3.org/2000/svg","svg"
   );

   svg.setAttribute("viewBox","0 0 620 560");
   svg.setAttribute("aria-label","Engineering execution stages");

   graph.append(svg);

   const legend=E("div",null,graph,"pipe-legend");

   for(const [label,status] of [
     ["Completed","completed"],
     ["Failed","failed"],
     ["Skipped","skipped"],
     ["Not recorded","unknown"]
   ]){

     const item=E("span",null,legend);
     const dot=E("i",null,item);

     dot.style.background=color(status);
     E("span",label,item);
   }

   const results=E("section",null,panel,"pipe-results");

   const history=E("section",null,panel,"pipe-history");

   E("small","REPOSITORY / WORKFLOW HISTORY",history);
   E("h3","Recorded executions",history);

   const previous=(workspace.workflows||[]).filter(
     item=>item.project_id===project
   );

   for(const item of previous){

     const detail=E("details",null,history,"record");

     E("summary",
       `${item.workflow_id} / ${item.status}`,
       detail
     );

     E("p",
       "Duration: "+formatTime(item.duration_seconds),
       detail
     );

     E("p",
       "Created: "+(item.created_at||"Unavailable"),
       detail
     );

     E("p",
       "Source integrity: "+
       (item.source_integrity_verified===true?
       "Verified":"Not verified"),
       detail
     );

     for(const blocker of item.blocking_reasons||[]){
       E("p",blocker,detail,"pipe-blocker");
     }

     E("p",
       "Deployment authorization: "+
       (item.deployment_authorized===false?
       "Disabled":"Unknown"),
       detail
     );

     const inspect=E(
       "button","Investigate workflow",detail
     );

     inspect.onclick=()=>investigate(
       ("Explain the implementation of workflow decision "+
       item.status+" and its reported blockers: "+
       (item.blocking_reasons||[]).join("; ")+
       ". Distinguish source evidence from supplied "+
       "historical workflow observations.").slice(0,1000)
     );
   }

   if(!previous.length){
     E("p","No historical workflows recorded.",history);
   }

   let selected=0;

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

   function T(x,y,value,size=12,parent=svg){

     const node=S("text",{
       x,y,
       fill:"#c1cec7",
       "font-size":size,
       "text-anchor":"middle",
       "font-family":"Segoe UI,Arial"
     },parent);

     node.textContent=value;

     return node;
   }

   function stages(){

     if(current.report?.stages?.length){
       return current.report.stages;
     }

     return standardStages.map(name=>({
       name,status:"not-recorded"
     }));
   }

   function inspectStage(){

     inspector.replaceChildren();

     const list=stages();

     const stage=list[
       Math.min(selected,list.length-1)
     ];

     E("small","STAGE INSPECTOR",inspector);

     E("h3",human(stage.name),inspector);

     const status=E(
       "span",human(stage.status),
       inspector,"pipe-stage-status"
     );

     status.style.color=color(stage.status);

     const information=[
       ["Duration",formatTime(stage.duration_seconds)],
       ["Started",stage.started_at||"Not recorded"],
       ["Finished",stage.finished_at||"Not recorded"]
     ];

     for(const [key,value] of information){

       const row=E("div",null,inspector,"pipe-info");

       E("small",key,row);
       E("span",value,row);
     }

     if(stage.reason){
       E("p",stage.reason,inspector);
     }

     if(stage.error){
       E("p",String(stage.error),inspector,"pipe-blocker");
     }

     if(stage.result&&typeof stage.result==="object"){

       const evidence=E("section",null,inspector);

       E("small","RECORDED EVIDENCE",evidence);

       for(const [key,value] of Object.entries(stage.result)){

         if(value===null||typeof value==="object"){
           continue;
         }

         const row=E("div",null,evidence,"pipe-info");

         E("small",human(key),row);
         E("span",String(value),row);
       }

       const detail=E("details",null,evidence);

       E("summary","Complete stage result",detail);

       E("pre",
         JSON.stringify(stage.result,null,2),
         detail
       );
     }

     const ask=E("button","Investigate stage with AI",inspector);

     ask.onclick=()=>investigate(
       (
         "Explain the implementation and security boundaries "+
         "of the "+stage.name+" workflow stage. "+
         "Reported stage status: "+stage.status+". "+
         "Cite source evidence and distinguish recorded "+
         "observations from source-derived conclusions."
       ).slice(0,1000)
     );
   }

   function graphDraw(){

     svg.replaceChildren();

     const list=stages();
     const count=list.length;

     for(const radius of [76,130,195,230]){

       S("circle",{
         cx:310,cy:270,r:radius,
         fill:"none",
         stroke:"#43534c",
         "stroke-width":.65,
         "stroke-dasharray":"2 6"
       });
     }

     for(let i=0;i<96;i++){

       const angle=i*Math.PI/48;

       S("line",{
         x1:310+234*Math.cos(angle),
         y1:270+234*Math.sin(angle),
         x2:310+(i%8===0?244:239)*Math.cos(angle),
         y2:270+(i%8===0?244:239)*Math.sin(angle),
         stroke:"#65796e",
         "stroke-width":i%8===0?1:.5
       });
     }

     const points=list.map((stage,i)=>{

       const angle=-Math.PI/2+i*Math.PI*2/count;

       return {
         stage,
         x:310+195*Math.cos(angle),
         y:270+195*Math.sin(angle),
         angle
       };
     });

     for(let i=0;i<count-1;i++){

       const a=points[i];
       const b=points[i+1];

       S("path",{
         d:`M${a.x} ${a.y} A195 195 0 0 1 ${b.x} ${b.y}`,
         fill:"none",
         stroke:color(a.stage.status),
         "stroke-width":1.5
       });
     }

     points.forEach((point,i)=>{

       S("line",{
         x1:310,y1:270,
         x2:point.x,y2:point.y,
         stroke:i===selected?"#b5c9bf":"#43544b",
         "stroke-dasharray":"3 6"
       });
     });

     S("circle",{
       cx:310,cy:270,r:88,
       fill:"#1a2522",
       stroke:"#829b8c"
     });

     S("circle",{
       cx:310,cy:270,r:78,
       fill:"none",
       stroke:"#42574b"
     });

     T(310,244,"WORKFLOW CONTROL",9);
     T(310,271,"CHRONOS",22);

     T(
       310,295,
       current.report?
       current.report.status.toUpperCase():
       current.status.toUpperCase(),
       10
     );

     points.forEach((point,i)=>{

       const node=S("g",{
         role:"button",
         tabindex:0,
         "aria-label":point.stage.name,
         "aria-pressed":String(i===selected),
         class:"pipe-node"
       });

       S("circle",{
         cx:point.x,cy:point.y,r:29,
         fill:i===selected?"#354b40":"#17221f",
         stroke:color(point.stage.status),
         "stroke-width":i===selected?2:1
       },node);

       S("circle",{
         cx:point.x,cy:point.y,r:22,
         fill:"none",
         stroke:"#667f70",
         "stroke-width":.6
       },node);

       T(
         point.x,point.y+4,
         String(i+1).padStart(2,"0"),
         12,node
       );

       const name=human(point.stage.name).split(" ");

       const direction=Math.sin(point.angle)<-.3?-1:1;

       const y=point.y+direction*42;

       name.forEach((word,k)=>{
         T(point.x,y+k*12,word,10,node);
       });

       const select=()=>{
         selected=i;
         graphDraw();
         inspectStage();
       };

       node.addEventListener("click",select);

       node.addEventListener("keydown",event=>{

         if(event.key==="Enter"||event.key===" "){
           event.preventDefault();
           select();
         }
       });
     });
   }

   function update(){

     if(!panel.isConnected)return;

     run.disabled=running;
     approval.disabled=running;

     activity.textContent=
       current.status.toUpperCase()+
       " / "+formatTime(current.elapsed);

     panel.classList.toggle(
       "pipe-running",
       running&&
       ["queued","running","submitting"].includes(
         current.status
       )
     );

     results.replaceChildren();

     if(current.error){

       E("p",current.error,results,"pipe-blocker");
     }

     if(current.report){

       const report=current.report;

       E("small","ENGINEERING DECISION",results);
       E("h2",human(report.status),results);

       E("p",
         "Workflow: "+report.workflow_id,
         results
       );

       E("p",
         "Recorded execution duration: "+
         formatTime(report.duration_seconds),
         results
       );

       E("p",
         report.source_integrity_verified===true?
         "Source integrity verified":
         "Source integrity not verified",
         results
       );

       E("p",
         "Release and deployment remain unauthorized.",
         results
       );

       for(const blocker of report.blocking_reasons||[]){

         E("p",blocker,results,"pipe-blocker");
       }

       const exportButton=E(
         "button","Export workflow evidence",results
       );

       exportButton.onclick=()=>{

         const blob=new Blob(
           [JSON.stringify(report,null,2)],
           {type:"application/json"}
         );

         const url=URL.createObjectURL(blob);
         const link=document.createElement("a");

         link.href=url;
         link.download=
           "chronos-workflow-"+report.workflow_id+".json";

         document.body.append(link);
         link.click();
         link.remove();

         setTimeout(
           ()=>URL.revokeObjectURL(url),1000
         );
       };

     }else{

       E("p",
         "Individual stage results become available "+
         "when the backend returns the finalized workflow.",
         results
       );
     }

     graphDraw();
     inspectStage();
   }

   run.onclick=()=>{

     const approved=approval.checked;

     if(approved&&!window.confirm(
       "Authorize isolated software validation "+
       "for the selected repository? "+
       "This does not authorize deployment."
     )){
       return;
     }

     execute(
       project,approved,api,update,
       async()=>{
         if(panel.isConnected)await refresh();
       }
     );
   };

   const watcher=setInterval(()=>{

     if(!panel.isConnected){
       clearInterval(watcher);
       return;
     }

     run.disabled=running;
     approval.disabled=running;

   },700);

   update();
 };

})();
