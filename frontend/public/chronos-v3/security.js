"use strict";

window.renderSecurity=async function(
 area,project,investigate,openPipeline
){

 const panel=document.createElement("section");
 panel.className="security-studio";
 area.append(panel);

 function E(tag,value,parent,cls){

   const node=document.createElement(tag);

   if(value!==null)node.textContent=String(value);

   if(cls)node.className=cls;

   parent.append(node);

   return node;
 }

 const colors={
   critical:"#cb777d",
   high:"#ce9681",
   medium:"#c6b18b",
   low:"#9bb2a3",
   unknown:"#7c878d"
 };

 const levels=Object.keys(colors);

 const header=E("div",null,panel,"sec-header");
 const title=E("div",null,header);

 E("small","ENGINEERING / SECURITY INTELLIGENCE",title);
 E("h2","Security posture.",title);

 const refresh=E("button","Open inspection workflow",header);
 refresh.onclick=openPipeline;

 const status=E("small","Loading security evidence",panel);

 let data;

 try{

   const response=await fetch(
     "./security/"+encodeURIComponent(project)+".json",
     {
       cache:"no-store",
       signal:AbortSignal.timeout(15000)
     }
   );

   if(!response.ok){
     throw Error("Security export unavailable");
   }

   data=await response.json();

   if(
     data.schema_version!==1||
     data.project_id!==project||
     data.read_only!==true||
     !Array.isArray(data.reports)||
     data.reports.some(r=>
       r.project_id!==project||
       r.deployment_authorized!==false
     )
   ){
     throw Error("Security context mismatch");
   }

 }catch(error){

   status.textContent=error.message;
   return;
 }

 if(!panel.isConnected)return;

 status.textContent=
   "HISTORICAL SECURITY EVIDENCE / EXPORTED "+
   new Date(data.exported_at).toLocaleString();

 if(!data.reports.length){

   E("p","No finalized security assessments.",panel);
   return;
 }

 const select=E("select",null,panel,"sec-select");
 select.setAttribute("aria-label","Security assessment");

 for(const report of data.reports){

   const option=E("option",
     report.scan_id+" / "+
     report.status+" / "+
     report.finding_count+" findings",
     select
   );

   option.value=report.scan_id;
 }

 const body=E("div",null,panel);

 function draw(){

   body.replaceChildren();

   const report=data.reports.find(
     item=>item.scan_id===select.value
   );

   if(!report)return;

   const posture=E("div",null,body,"sec-posture");

   const chart=E("section",null,posture,"sec-radial");

   const svg=document.createElementNS(
     "http://www.w3.org/2000/svg","svg"
   );

   svg.setAttribute("viewBox","0 0 400 380");
   svg.setAttribute("aria-label","Finding severity distribution");

   chart.append(svg);

   function S(tag,attributes){

     const node=document.createElementNS(
       "http://www.w3.org/2000/svg",tag
     );

     for(const [k,v] of Object.entries(attributes)){
       node.setAttribute(k,v);
     }

     svg.append(node);
     return node;
   }

   function T(x,y,value,size,color){

     const node=S("text",{
       x,y,
       "font-size":size,
       "text-anchor":"middle",
       fill:color||"#c9d8cf"
     });

     node.textContent=value;
     return node;
   }

   for(const r of [80,112,140,159]){

     S("circle",{
       cx:200,cy:184,r,
       fill:"none",
       stroke:"#43534d",
       "stroke-width":.6,
       "stroke-dasharray":"3 5"
     });
   }

   for(let i=0;i<100;i++){

     const a=i*Math.PI/50;

     S("line",{
       x1:200+161*Math.cos(a),
       y1:184+161*Math.sin(a),
       x2:200+168*Math.cos(a),
       y2:184+168*Math.sin(a),
       stroke:"#566b60",
       "stroke-width":.6
     });
   }

   const circumference=2*Math.PI*125;

   S("circle",{
     cx:200,cy:184,r:125,
     fill:"none",
     stroke:"#293732",
     "stroke-width":18
   });

   let offset=0;

   if(report.finding_count>0){

     for(const level of levels){

       const count=level==="unknown"?
         Object.entries(report.severity)
         .filter(([key])=>
           key==="unknown"||!levels.includes(key)
         )
         .reduce((sum,[,value])=>sum+value,0):
         report.severity[level]||0;

       const length=
         count/report.finding_count*circumference;

       if(length<=0)continue;

       S("circle",{
         cx:200,cy:184,r:125,
         fill:"none",
         stroke:colors[level],
         "stroke-width":18,
         "stroke-dasharray":
           `${length} ${circumference-length}`,
         "stroke-dashoffset":-offset,
         transform:"rotate(-90 200 184)"
       });

       offset+=length;
     }
   }

   T(200,146,"RECORDED FINDINGS",10);
   T(200,202,report.finding_count,49);
   T(200,228,report.status.toUpperCase(),11,
     report.status==="passed"?
     "#a4c9b2":"#cbb28a"
   );

   const legend=E("div",null,chart,"sec-legend");

   for(const level of levels){

     const item=E("div",null,legend);
     const dot=E("i",null,item);
     dot.style.background=colors[level];

     E("span",level,item);

     const count=level==="unknown"?
       Object.entries(report.severity)
       .filter(([key])=>
         key==="unknown"||!levels.includes(key)
       )
       .reduce((sum,[,value])=>sum+value,0):
       report.severity[level]||0;

     E("strong",count,item);
   }

   const policy=E("section",null,posture,"sec-policy");

   E("small","DETERMINISTIC SECURITY GATE",policy);
   E("h2",report.status,policy);

   const rows=[
     ["Assessment",report.scan_id],
     ["Source files",report.snapshot.files??"Unknown"],
     ["Snapshot omissions",
       report.snapshot.omission_count],
     ["Database age at scan",
       report.database_age_hours==null?
       "Unknown":
       report.database_age_hours+" hours"],
     ["SBOM",report.sbom?"Available":"Unavailable"],
     ["Deployment","Unauthorized"]
   ];

   for(const [key,value] of rows){

     const row=E("div",null,policy,"sec-row");
     E("small",key,row);
     E("span",value,row);
   }

   for(const reason of [
     ...report.blocking_reasons,
     ...report.review_reasons
   ]){

     E("p",reason,policy,"sec-reason");
   }

   if(report.status==="passed"){

     E("p",
       "Passed the configured assessment policy. "+
       "This is not a security certification.",
       policy
     );
   }

   const scanners=E("section",null,body,"sec-section");

   E("small","ASSESSMENT ENGINES",scanners);
   E("h2","Scanner execution",scanners);

   for(const engine of report.engines){

     const row=E("div",null,scanners,"sec-row");

     E("strong",engine.engine,row);

     E("span",engine.status,row);

     E("span",
       engine.finding_count==null?
       "—":
       engine.finding_count+" findings",
       row
     );
   }

   const section=E("section",null,body,"sec-section");

   E("small","FINDING EXPLORER",section);
   E("h2","Exposure analysis",section);

   const controls=E("div",null,section,"sec-controls");

   const severity=E("select",null,controls);

   severity.setAttribute("aria-label","Filter severity");

   for(const level of ["all",...levels]){

     const option=E("option",level, severity);
     option.value=level;
   }

   const search=E("input",null,controls);

   search.placeholder="Search findings...";
   search.setAttribute("aria-label","Search findings");

   const findings=E("div",null,section);

   function drawFindings(){

     findings.replaceChildren();

     const query=search.value.toLowerCase();

     const matching=report.findings.filter(item=>{

       const level=levels.includes(item.severity)?
         item.severity:"unknown";

       return (
         (severity.value==="all"||
          level===severity.value)
         &&
         JSON.stringify(item)
           .toLowerCase()
           .includes(query)
       );
     });

     E("small",
       matching.length+" matching findings",
       findings
     );

     if(report.findings_truncated){

       E("p",
         "Finding display limited to 2,000 records.",
         findings
       );
     }

     for(const item of matching){

       const detail=E(
         "details",null,findings,"sec-finding"
       );

       const summary=E("summary",null,detail);

       const level=E(
         "span",item.severity||"unknown",summary
       );

       level.style.color=
         colors[item.severity]||colors.unknown;

       E("strong",item.rule||"Unknown rule",summary);

       E("small",item.category||"Unclassified",summary);

       const evidence=E("div",null,detail,"sec-detail");

       for(const [key,value] of Object.entries(item)){

         if(value===null||value===undefined){
           continue;
         }

         const row=E("div",null,evidence,"sec-row");

         E("small",key.replaceAll("_"," "),row);
         E("span",value,row);
       }

       if(item.category==="credential-exposure"){

         E("p",
           "Credential content is intentionally excluded. "+
           "Review whether it is a genuine credential "+
           "or a test fixture. Rotate genuine credentials.",
           evidence
         );

       }else{

         const ask=E(
           "button","Investigate with AI",evidence
         );

         ask.onclick=()=>investigate(
           (
             "Investigate the reported security finding "+
             String(item.rule||"")+
             " in "+String(item.path||"")+
             " at line "+String(item.line||"unknown")+
             ". Explain the actual code, distinguish "+
             "a genuine vulnerability from a false "+
             "positive, and recommend a safe correction "+
             "with source citations. Do not bypass policy."
           ).slice(0,1000)
         );
       }
     }

     if(!matching.length){

       E("p","No matching recorded findings.",findings);
     }
   }

   severity.onchange=drawFindings;
   search.oninput=drawFindings;

   drawFindings();

   const sbom=E("section",null,body,"sec-section");

   E("small","SOFTWARE SUPPLY CHAIN",sbom);
   E("h2","Bill of materials",sbom);

   if(report.sbom){

     E("p",
       "CycloneDX "+report.sbom.spec_version+
       " / "+report.sbom.total_components+
       " recorded components",
       sbom
     );

     const filter=E("input",null,sbom,"search");

     filter.placeholder="Find component...";
     filter.setAttribute("aria-label","Find SBOM component");

     const list=E("div",null,sbom);

     function components(){

       list.replaceChildren();

       const query=filter.value.toLowerCase();

       const matching=report.sbom.components.filter(
         item=>JSON.stringify(item)
         .toLowerCase().includes(query)
       );

       for(const item of matching.slice(0,200)){

         const row=E("div",null,list,"sec-row");

         E("strong",item.name||"Unknown",row);
         E("span",item.version||"Unknown version",row);
         E("small",item.type||"Unknown type",row);
       }

       E("p",
         "Showing "+Math.min(matching.length,200)+
         " of "+matching.length+" matching exported components.",
         list
       );

       if(report.sbom.truncated){
         E("p","SBOM export is truncated.",list);
       }
     }

     filter.oninput=components;
     components();

   }else{

     E("p","No valid SBOM evidence available.",sbom);
   }

   const footer=E("section",null,body,"sec-section");

   const exportButton=E(
     "button","Export normalized security evidence",footer
   );

   exportButton.onclick=()=>{

     const blob=new Blob(
       [JSON.stringify(report,null,2)],
       {type:"application/json"}
     );

     const url=URL.createObjectURL(blob);

     const link=document.createElement("a");
     link.href=url;
     link.download="chronos-security-"+report.scan_id+".json";

     document.body.append(link);
     link.click();
     link.remove();

     setTimeout(()=>URL.revokeObjectURL(url),1000);
   };

   for(const limitation of report.limitations){

     E("p",limitation,footer);
   }
 }

 select.onchange=draw;

 draw();
};
