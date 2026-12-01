"use strict";

window.renderRemediation=async function(
 area,project,investigate,openSecurity
){

 const panel=document.createElement("section");
 panel.className="remediation-studio";
 area.append(panel);

 function E(tag,value,parent,cls){

   const element=document.createElement(tag);

   if(value!==null){
     element.textContent=String(value);
   }

   if(cls)element.className=cls;

   parent.append(element);

   return element;
 }

 function row(parent,key,value){

   const item=E("div",null,parent,"rem-row");

   E("small",key,item);
   E("span",value??"Unavailable",item);
 }

 const header=E("div",null,panel,"rem-heading");
 const title=E("div",null,header);

 E("small","ENGINEERING / CONTROLLED REMEDIATION",title);
 E("h2","Change with evidence.",title);

 const security=E("button","Security findings",header);
 security.onclick=openSecurity;

 const status=E(
   "small","Loading candidate evidence...",panel
 );

 let data;

 try{

   const response=await fetch(
     "./remediation/"+encodeURIComponent(project)+".json",
     {
       cache:"no-store",
       signal:AbortSignal.timeout(15000)
     }
   );

   if(!response.ok){
     throw Error("Remediation evidence unavailable");
   }

   data=await response.json();

   if(
     data.schema_version!==1||
     data.project_id!==project||
     data.read_only!==true||
     !Array.isArray(data.records)||
     data.records.some(r=>
       r.project_id!==project||
       r.deployment_authorized!==false||
       r.source_modified!==false
     )
   ){
     throw Error("Invalid remediation context");
   }

 }catch(error){

   status.textContent=error.message;
   return;
 }

 if(!panel.isConnected)return;

 status.textContent=
   "HISTORICAL CANDIDATE EVIDENCE / "+
   new Date(data.exported_at).toLocaleString();

 if(!data.records.length){

   E("h3","No dependency patch candidates",panel);

   E("p",
     "No recorded candidates are available for this "+
     "repository. Static-code findings and potential "+
     "credential exposures require manual review.",
     panel
   );

   return;
 }

 const select=E("select",null,panel,"rem-select");

 select.setAttribute(
   "aria-label","Remediation candidate"
 );

 for(const record of data.records){

   const option=E("option",
     record.patch_id+" / "+
     (record.finding.package||"Candidate")+
     " / "+record.status,
     select
   );

   option.value=record.patch_id;
 }

 const content=E("div",null,panel);

 function draw(){

   content.replaceChildren();

   const record=data.records.find(
     item=>item.patch_id===select.value
   );

   if(!record)return;

   const finding=record.finding;
   const comparison=record.comparison||{};
   const compatibility=record.compatibility;

   const version=E("div",null,content,"rem-version");

   const original=E("div",null,version);

   E("small","ORIGINAL DEPENDENCY",original);
   E("h2",finding.old_version||"—",original);
   E("p",finding.package||"Unknown",original);

   E("span","→",version,"rem-arrow");

   const candidate=E("div",null,version);

   E("small","ISOLATED CANDIDATE",candidate);
   E("h2",finding.proposed_version||"—",candidate);
   E("p",finding.package||"Unknown",candidate);

   const layout=E("div",null,content,"rem-layout");

   const diagram=E("section",null,layout,"rem-diagram");
   const inspector=E("section",null,layout,"rem-inspector");

   const svg=document.createElementNS(
     "http://www.w3.org/2000/svg","svg"
   );

   svg.setAttribute("viewBox","0 0 440 420");
   svg.setAttribute(
     "aria-label","Remediation assessment lifecycle"
   );

   diagram.append(svg);

   function S(tag,attrs,parent=svg){

     const element=document.createElementNS(
       "http://www.w3.org/2000/svg",tag
     );

     for(const [key,value] of Object.entries(attrs)){
       element.setAttribute(key,value);
     }

     parent.append(element);

     return element;
   }

   function T(x,y,text,size,parent=svg){

     const element=S("text",{
       x,y,
       fill:"#c1d1c7",
       "font-size":size,
       "text-anchor":"middle"
     },parent);

     element.textContent=text;
   }

   const phases=[
     {
       name:"Detection",
       status:record.scan_id?"Recorded":"Unknown",
       detail:record.scan_id||"No scan reference"
     },
     {
       name:"Candidate",
       status:record.patch?"Verified diff":"Unavailable",
       detail:record.patch?.sha256||"No verified patch"
     },
     {
       name:"Rescan",
       status:comparison.candidate_security_status||"Unknown",
       detail:record.candidate_scan_id||"No scan reference"
     },
     {
       name:"Target",
       status:comparison.target_finding_resolved===true?
         "Resolved":"Not established",
       detail:finding.rule||"No rule reference"
     },
     {
       name:"Compatibility",
       status:compatibility?.status||"Not tested",
       detail:"Smoke and collection tests are not full tests."
     },
     {
       name:"Review",
       status:"Required",
       detail:"No source modification or deployment authorized."
     }
   ];

   let active=0;

   function inspect(){

     inspector.replaceChildren();

     E("small","REMEDIATION STAGE",inspector);
     E("h3",phases[active].name,inspector);

     row(inspector,"Status",phases[active].status);

     E("p",phases[active].detail,inspector);

     row(inspector,"Finding",finding.rule);
     row(inspector,"Affected file",finding.path);

     row(inspector,"Source modified","No");

     row(inspector,"Original source check",
       record.original_source_verified===true?
       "Verified during candidate assessment":
       "Not established"
     );

     row(inspector,"Deployment","Unauthorized");

     const ask=E(
       "button","Investigate candidate with AI",inspector
     );

     ask.onclick=()=>investigate(
       (
         "Explain the proposed dependency correction "+
         finding.package+" from "+finding.old_version+
         " to "+finding.proposed_version+
         " for "+finding.rule+
         ". The historical candidate status is "+
         record.status+
         ". Explain remaining security and compatibility "+
         "requirements without claiming deployment authorization."
       ).slice(0,1000)
     );
   }

   function graph(){

     svg.replaceChildren();

     for(const r of [65,100,140,174]){

       S("circle",{
         cx:220,cy:203,r,
         fill:"none",
         stroke:"#42574c",
         "stroke-dasharray":"2 5"
       });
     }

     for(let i=0;i<72;i++){

       const a=i*Math.PI/36;

       S("line",{
         x1:220+176*Math.cos(a),
         y1:203+176*Math.sin(a),
         x2:220+183*Math.cos(a),
         y2:203+183*Math.sin(a),
         stroke:"#657e70",
         "stroke-width":.6
       });
     }

     phases.forEach((phase,i)=>{

       const a=-Math.PI/2+i*Math.PI/3;
       const x=220+140*Math.cos(a);
       const y=203+140*Math.sin(a);

       S("line",{
         x1:220,y1:203,x2:x,y2:y,
         stroke:"#6a8475",
         "stroke-dasharray":"3 5"
       });

       const node=S("g",{
         role:"button",
         tabindex:0,
         "aria-label":phase.name,
         class:"rem-node"
       });

       S("circle",{
         cx:x,cy:y,r:30,
         fill:i===active?"#3b5145":"#192722",
         stroke:"#98b0a1"
       },node);

       T(x,y+4,String(i+1).padStart(2,"0"),12,node);

       T(x,y+(i===0?-39:44),phase.name,11,node);

       const selectPhase=()=>{
         active=i;graph();inspect();
       };

       node.addEventListener("click",selectPhase);

       node.addEventListener("keydown",event=>{
         if(event.key==="Enter"||event.key===" "){
           event.preventDefault();
           selectPhase();
         }
       });
     });

     S("circle",{
       cx:220,cy:203,r:64,
       fill:"#1b2a24",
       stroke:"#8aa595"
     });

     T(220,193,"CANDIDATE",12);
     T(220,213,"HUMAN REVIEW",10);
   }

   graph();
   inspect();

   const comparisonArea=E(
     "section",null,content,"rem-section"
   );

   E("small","BEFORE / AFTER",comparisonArea);
   E("h2","Security impact",comparisonArea);

   const maximum=Math.max(
     comparison.baseline_findings||0,
     comparison.candidate_findings||0,
     1
   );

   for(const [name,value] of [
     ["Baseline findings",comparison.baseline_findings],
     ["Candidate findings",comparison.candidate_findings]
   ]){

     const item=E(
       "div",null,comparisonArea,"rem-measurement"
     );

     row(item,name,value);

     const track=E("div",null,item,"rem-track");

     if(typeof value==="number"){

       const bar=E("div",null,track,"rem-bar");

       bar.style.width=
         Math.min(100,Math.max(0,value/maximum*100))+"%";
     }
   }

   row(comparisonArea,"Removed findings",
     comparison.removed_findings);

   row(comparisonArea,"Introduced findings",
     comparison.introduced_findings);

   row(comparisonArea,"Candidate security decision",
     comparison.candidate_security_status);

   if(comparison.candidate_security_status!=="passed"){

     E("p",
       "The complete security gate has not passed. "+
       "Target remediation does not authorize release.",
       comparisonArea,"rem-warning"
     );
   }

   const patch=E("section",null,content,"rem-section");

   E("small","FINGERPRINT-VERIFIED PATCH",patch);
   E("h2","Proposed source change",patch);

   if(record.patch?.fingerprint_verified===true){

     const editor=E("div",null,patch,"rem-diff");

     for(const line of record.patch.text.split("\n")){

       const item=E("div",line,editor);

       if(line.startsWith("+")&&!line.startsWith("+++")){
         item.className="rem-add";
       }

       if(line.startsWith("-")&&!line.startsWith("---")){
         item.className="rem-remove";
       }
     }

     row(patch,"Patch SHA-256",record.patch.sha256);

     const download=E("button","Export candidate patch",patch);

     download.onclick=()=>{

       const blob=new Blob(
         [record.patch.text],
         {type:"text/plain"}
       );

       const url=URL.createObjectURL(blob);

       const link=document.createElement("a");
       link.href=url;
       link.download="chronos-"+record.patch_id+".patch";

       document.body.append(link);
       link.click();
       link.remove();

       setTimeout(()=>URL.revokeObjectURL(url),1000);
     };

   }else{

     E("p",
       "No verified, permitted patch difference available.",
       patch
     );
   }

   const tests=E("section",null,content,"rem-section");

   E("small","COMPATIBILITY ASSURANCE",tests);
   E("h2","Validation evidence",tests);

   if(compatibility){

     row(tests,"Recorded decision",compatibility.status);

     row(tests,"Duration",
       compatibility.duration_seconds);

     row(tests,"Full test suite executed",
       compatibility.full_test_suite_executed===false?
       "No":"Not established");

     for(const [name,environment] of Object.entries(
       compatibility.environments
     )){

       E("h3",name,tests);

       for(const [key,value] of Object.entries(environment)){
         row(tests,key.replaceAll("_"," "),String(value));
       }
     }

     for(const limitation of compatibility.limitations){
       E("p",limitation,tests);
     }

   }else{

     E("p","Compatibility evidence unavailable.",tests);
   }

   const review=E("section",null,content,"rem-section");

   E("small","CHANGE GOVERNANCE",review);
   E("h2","Human review required",review);

   E("p",
     "This workspace cannot merge, apply or deploy patches. "+
     "Historical validation must be repeated when source changes.",
     review
   );

   for(const limitation of record.limitations){
     E("p",limitation,review);
   }
 }

 select.onchange=draw;
 draw();

};
