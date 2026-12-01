"use strict";

window.renderReleases=async function(
 area,project,initial,investigate
){

 const panel=document.createElement("section");
 panel.className="release-studio";
 area.append(panel);

 function E(tag,value,parent,cls){
   const node=document.createElement(tag);
   if(value!==null)node.textContent=String(value);
   if(cls)node.className=cls;
   parent.append(node);
   return node;
 }

 function row(parent,key,value){
   const item=E("div",null,parent,"release-row");
   E("small",key,item);
   E("span",value??"Unavailable",item);
 }

 E("small","ENGINEERING / RELEASE GOVERNANCE",panel);
 E("h2","Evidence before activation.",panel);

 const status=E("small","Loading release evidence",panel);

 let data;

 try{

   const response=await fetch(
     "./releases/"+encodeURIComponent(project)+".json",
     {
       cache:"no-store",
       signal:AbortSignal.timeout(15000)
     }
   );

   if(!response.ok)throw Error("Release evidence unavailable");

   data=await response.json();

   if(
     data.schema_version!==1||
     data.project_id!==project||
     data.read_only!==true||
     data.deployment_authorized!==false||
     !Array.isArray(data.releases)||
     !Array.isArray(data.applications)||
     [...data.releases,...data.applications].some(
       item=>item.project_id!==project||
             item.deployment_authorized!==false
     )
   ){
     throw Error("Invalid release context");
   }

 }catch(error){

   status.textContent=error.message;
   return;
 }

 if(!panel.isConnected)return;

 status.textContent=
   "HISTORICAL EVIDENCE / VERIFIED AT EXPORT "+
   new Date(data.exported_at).toLocaleString();

 const toolbar=E("div",null,panel,"release-toolbar");

 const category=E("select",null,toolbar);

 category.setAttribute("aria-label","Release category");

 for(const [value,label] of [
   ["releases","Governance candidates"],
   ["applications","Application artifacts"]
 ]){

   const option=E("option",label,category);
   option.value=value;
 }

 category.value=initial==="Applications"?
   "applications":"releases";

 const body=E("div",null,panel);

 function render(){

   body.replaceChildren();

   const records=data[category.value];

   const select=E("select",null,body,"release-select");

   select.setAttribute("aria-label","Release candidate");

   if(!records.length){

     E("h3","No recorded candidates",body);

     E("p",
       "No release evidence is available for the selected repository.",
       body
     );

     select.disabled=true;

     return;
   }

   records.forEach((record,index)=>{

     const option=E("option",
       (record.application_id||record.release_id)+
       " / "+record.status,select);

     option.value=String(index);
   });

   const content=E("div",null,body);

   function draw(){

     content.replaceChildren();

     const record=records[Number(select.value)];

     if(!record)return;

     const layout=E("div",null,content,"release-layout");

     const graph=E("section",null,layout,"release-graph");
     const inspector=E("section",null,layout,"release-inspector");

     const svg=document.createElementNS(
       "http://www.w3.org/2000/svg","svg"
     );

     svg.setAttribute("viewBox","0 0 480 440");
     svg.setAttribute("aria-label","Release evidence lifecycle");

     graph.append(svg);

     const phases=[
       ["Governance",record.release_id?"Recorded":"Unknown"],
       ["Artifact",record.artifact.status],
       ["Integrity",record.artifact.verified?"Matched":"Not verified"],
       ["Assurance",record.assurance?.status||"Not established"],
       ["Review",record.approval?"Record available":"Required"],
       ["Activation","Unauthorized"]
     ];

     let selected=2;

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
         fill:"#c2d2c9",
         "font-size":size,
         "text-anchor":"middle"
       },parent);

       node.textContent=value;
     }

     function inspect(){

       inspector.replaceChildren();

       E("small","RELEASE EVIDENCE INSPECTOR",inspector);
       E("h3",phases[selected][0],inspector);

       row(inspector,"Recorded status",phases[selected][1]);
       row(inspector,"Release ID",record.release_id);
       row(inspector,"Application ID",record.application_id);
       row(inspector,"Candidate status",record.status);
       row(inspector,"Deployment","Unauthorized");

       if(selected===2){

         row(inspector,"Expected SHA-256",
           record.artifact.expected_sha256);

         row(inspector,"Measured SHA-256",
           record.artifact.actual_sha256);
       }

       if(selected===3){

         row(inspector,"Performance validation",
           record.assurance?.performance_validation);
       }

       if(selected===4){

         E("p",
           "A local review record is not cryptographic proof "+
           "of reviewer identity or deployment authorization.",
           inspector
         );
       }
     }

     function diagram(){

       svg.replaceChildren();

       for(const radius of [65,100,145,182]){

         S("circle",{
           cx:240,cy:212,r:radius,
           fill:"none",stroke:"#43574c",
           "stroke-width":.7,
           "stroke-dasharray":"2 5"
         });
       }

       for(let i=0;i<100;i++){

         const a=i*Math.PI/50;

         S("line",{
           x1:240+184*Math.cos(a),
           y1:212+184*Math.sin(a),
           x2:240+190*Math.cos(a),
           y2:212+190*Math.sin(a),
           stroke:"#677f72","stroke-width":.6
         });
       }

       phases.forEach(([name,value],i)=>{

         const a=-Math.PI/2+i*Math.PI/3;
         const x=240+145*Math.cos(a);
         const y=212+145*Math.sin(a);

         S("line",{
           x1:240,y1:212,x2:x,y2:y,
           stroke:"#6b8275",
           "stroke-dasharray":"3 5"
         });

         const node=S("g",{
           role:"button",
           tabindex:0,
           "aria-label":name,
           "aria-pressed":String(i===selected),
           class:"release-node"
         });

         S("circle",{
           cx:x,cy:y,r:30,
           fill:i===selected?"#40574b":"#192722",
           stroke:i===5?"#b99a84":"#98b2a2",
           "stroke-width":i===selected?2:1
         },node);

         S("circle",{
           cx:x,cy:y,r:23,
           fill:"none",stroke:"#647f70",
           "stroke-width":.6
         },node);

         T(x,y+4,String(i+1).padStart(2,"0"),12,node);
         T(x,y+(i===0?-39:44),name,11,node);

         const activate=()=>{
           selected=i;
           diagram();
           inspect();
         };

         node.addEventListener("click",activate);

         node.addEventListener("keydown",event=>{

           if(event.key==="Enter"||event.key===" "){
             event.preventDefault();
             activate();
           }
         });
       });

       S("circle",{
         cx:240,cy:212,r:62,
         fill:"#20332a",stroke:"#8ba797"
       });

       T(240,202,"RELEASE CONTROL",11);
       T(240,225,"REVIEW ONLY",10);
     }

     diagram();
     inspect();

     const artifact=E("section",null,content,"release-section");

     E("small","ARTIFACT INTEGRITY",artifact);
     E("h2","Measured fingerprints",artifact);

     row(artifact,"Artifact",record.artifact.filename);
     row(artifact,"Integrity",record.artifact.status);

     row(artifact,"Expected size",
       record.artifact.expected_bytes);

     row(artifact,"Measured size",
       record.artifact.actual_bytes);

     row(artifact,"Recorded SHA-256",
       record.artifact.expected_sha256);

     row(artifact,"Measured SHA-256",
       record.artifact.actual_sha256);

     E("p",
       "A matching fingerprint establishes consistency "+
       "with the recorded artifact. It does not prove "+
       "current source freshness or safe deployment.",
       artifact
     );

     const evidence=E("section",null,content,"release-section");

     E("small","GOVERNANCE / ASSURANCE",evidence);
     E("h2","Engineering evidence",evidence);

     for(const key of [
       "manifest","runtime_health","approval","assurance"
     ]){

       if(!record[key])continue;

       const detail=E("details",null,evidence,"record");

       E("summary",key.replaceAll("_"," "),detail);

       E("pre",JSON.stringify(record[key],null,2),detail);
     }

     if(record.application_id){

       row(evidence,"Linked governance record",
         record.governance_record_available?
         "Available":"Unavailable");

       row(evidence,"Runtime health",
         record.runtime_health?.status);

       row(evidence,"Artifact assurance",
         record.assurance?.status||"Not established");
     }

     const restrictions=E(
       "section",null,content,"release-section"
     );

     E("h2","Activation remains restricted",restrictions);

     E("p",
       "Historical candidates require current source verification, "+
       "security validation, artifact assurance, performance "+
       "assessment and applicable human review.",
       restrictions,"release-warning"
     );

     const ask=E(
       "button","Investigate release requirements",restrictions
     );

     ask.onclick=()=>investigate(
       "Explain this repository's release governance, "+
       "artifact assurance and authorization boundaries. "+
       "Cite current source evidence. Do not treat historical "+
       "candidate records as current deployment authorization."
     );

     const exportButton=E(
       "button","Export release evidence",restrictions
     );

     exportButton.onclick=()=>{

       const blob=new Blob(
         [JSON.stringify(record,null,2)],
         {type:"application/json"}
       );

       const url=URL.createObjectURL(blob);

       const link=document.createElement("a");
       link.href=url;

       link.download="chronos-release-"+
         (record.application_id||record.release_id)+".json";

       document.body.append(link);
       link.click();
       link.remove();

       setTimeout(()=>URL.revokeObjectURL(url),1000);
     };
   }

   select.onchange=draw;
   draw();
 }

 category.onchange=render;
 render();
};
