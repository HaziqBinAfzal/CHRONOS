"use strict";

window.renderPerformance=async function(
 area,project,investigate
){

 const panel=document.createElement("section");
 panel.className="performance-studio";
 area.append(panel);

 function E(tag,value,parent,cls){

   const node=document.createElement(tag);

   if(value!==null){
     node.textContent=String(value);
   }

   if(cls)node.className=cls;

   parent.append(node);

   return node;
 }

 function row(parent,key,value){

   const item=E("div",null,parent,"perf-row");

   E("small",key,item);
   E("span",value??"Unavailable",item);
 }

 function number(value,digits=2){

   return typeof value==="number"&&Number.isFinite(value)?
     value.toLocaleString(undefined,{
       maximumFractionDigits:digits
     }):"—";
 }

 const title=E("div",null,panel,"perf-heading");

 E("small","ENGINEERING / PERFORMANCE INTELLIGENCE",title);
 E("h2","Measure the difference.",title);

 if(project!=="98dcc8bfc8c7c70d"){

   E("p",
     "No repository-specific benchmark adapter is "+
     "configured here. CHRONOS reference measurements "+
     "must not be attributed to this repository.",
     panel
   );

   return;
 }

 const status=E("small","Loading benchmark evidence",panel);

 let data;

 try{

   const response=await fetch("./performance.json",{
     cache:"no-store",
     signal:AbortSignal.timeout(15000)
   });

   if(!response.ok){

     throw Error("Performance evidence unavailable");
   }

   data=await response.json();

   if(
     data.schema_version!==1||
     data.scope!=="CHRONOS reference application"||
     data.deployment_authorized!==false||
     data.read_only!==true||
     !Array.isArray(data.benchmarks)||
     !data.benchmarks.length
   ){

     throw Error("Invalid performance evidence");
   }

 }catch(error){

   status.textContent=error.message;
   return;
 }

 if(!panel.isConnected)return;

 status.textContent=
   "HISTORICAL REFERENCE BENCHMARKS / "+
   new Date(data.exported_at).toLocaleString();

 const controls=E("div",null,panel,"perf-controls");

 const select=E("select",null,controls);

 select.setAttribute(
   "aria-label","Candidate benchmark"
 );

 data.benchmarks.forEach((report,index)=>{

   const option=E(
     "option",report.label,select
   );

   option.value=String(index);
 });

 if(data.benchmarks.length>1){
   select.value="1";
 }

 const metrics=[
   ["p50_ms","Median latency","ms",4],
   ["p95_ms","P95 latency","ms",4],
   ["p99_ms","P99 latency","ms",4],
   ["throughput","Throughput","tx/s",0],
   ["peak_memory_bytes","Peak traced memory","MiB",4],
   ["variability_pct","Measurement variability","%",2]
 ];

 const metric=E("select",null,controls);

 metric.setAttribute(
   "aria-label","Performance metric"
 );

 for(const [key,label] of metrics){

   const option=E("option",label,metric);
   option.value=key;
 }

 const chartArea=E("section",null,panel,"perf-chart");
 const inspector=E("section",null,panel,"perf-inspector");

 let selectedWorkload=null;

 function draw(){

   chartArea.replaceChildren();
   inspector.replaceChildren();

   const baseline=data.benchmarks[0];
   const candidate=data.benchmarks[Number(select.value)];

   if(!candidate)return;

   const definition=metrics.find(
     item=>item[0]===metric.value
   );

   const [key,label,unit,digits]=definition;

   const sizes=baseline.results.map(
     item=>item.workload_size
   );

   const before=new Map(
     baseline.results.map(
       item=>[item.workload_size,item]
     )
   );

   const after=new Map(
     candidate.results.map(
       item=>[item.workload_size,item]
     )
   );

   function value(item){

     const measured=item?.[key];

     if(
       typeof measured!=="number"||
       !Number.isFinite(measured)
     ){
       return null;
     }

     return key==="peak_memory_bytes"?
       measured/1048576:measured;
   }

   const values=sizes.flatMap(
     size=>[
       value(before.get(size)),
       value(after.get(size))
     ]
   ).filter(item=>item!==null);

   const maximum=Math.max(...values,0.0001);

   E("h3",label,chartArea);

   E("small",
     "RECORDED MEASUREMENTS / "+unit,
     chartArea
   );

   const svg=document.createElementNS(
     "http://www.w3.org/2000/svg","svg"
   );

   svg.setAttribute("viewBox","0 0 700 330");
   svg.setAttribute(
     "aria-label",label+" by workload size"
   );

   chartArea.append(svg);

   function S(tag,attributes){

     const node=document.createElementNS(
       "http://www.w3.org/2000/svg",tag
     );

     for(const [key,value] of Object.entries(attributes)){
       node.setAttribute(key,value);
     }

     svg.append(node);

     return node;
   }

   function T(x,y,text,size=11,anchor="middle"){

     const node=S("text",{
       x,y,
       "font-size":size,
       "text-anchor":anchor,
       fill:"#aabdb2"
     });

     node.textContent=text;
   }

   const left=95;
   const right=650;
   const top=25;
   const bottom=265;

   function x(index){

     return sizes.length===1?
       (left+right)/2:
       left+index*(right-left)/(sizes.length-1);
   }

   function y(measurement){

     return bottom-
       measurement/maximum*(bottom-top);
   }

   for(let i=0;i<=5;i++){

     const tick=maximum*i/5;
     const position=y(tick);

     S("line",{
       x1:left,y1:position,
       x2:right,y2:position,
       stroke:"#33463c",
       "stroke-width":.7,
       "stroke-dasharray":"3 5"
     });

     T(
       left-12,position+4,
       number(tick,digits),
       10,"end"
     );
   }

   sizes.forEach((size,index)=>{

     const position=x(index);

     S("line",{
       x1:position,y1:top,
       x2:position,y2:bottom,
       stroke:"#33463c",
       "stroke-width":.7
     });

     T(position,292,number(size,0),11);
   });

   T(375,316,"TRANSACTIONS PER WORKLOAD",9);

   const series=[
     [before,"#788e80","Baseline"],
     [after,"#d0e1d6","Selected"]
   ];

   for(const [records,color,name] of series){

     let path="";
     let previous=false;

     sizes.forEach((size,index)=>{

       const measured=value(records.get(size));

       if(measured===null){
         previous=false;
         return;
       }

       path+=
         (previous?"L":"M")+
         x(index)+" "+y(measured)+" ";

       previous=true;
     });

     S("path",{
       d:path,
       fill:"none",
       stroke:color,
       "stroke-width":2.5,
       "stroke-linejoin":"round"
     });

     sizes.forEach((size,index)=>{

       const measured=value(records.get(size));

       if(measured===null)return;

       const point=S("circle",{
         cx:x(index),cy:y(measured),
         r:selectedWorkload===size?7:4,
         fill:"#16231c",
         stroke:color,
         "stroke-width":2,
         role:"button",
         tabindex:0,
         "aria-label":
           name+" "+size+": "+number(measured,digits)
       });

       const activate=()=>{

         selectedWorkload=size;
         draw();
       };

       point.addEventListener("click",activate);

       point.addEventListener("keydown",event=>{

         if(event.key==="Enter"||event.key===" "){
           event.preventDefault();
           activate();
         }
       });
     });
   }

   const legend=E("div",null,chartArea,"perf-legend");

   for(const [records,color,name] of series){

     const item=E("span",null,legend);

     const dot=E("i",null,item);
     dot.style.background=color;

     E("span",name,item);
   }

   E("p",
     "Visual comparison only. Use the recorded "+
     "regression decision to establish policy compliance.",
     chartArea
   );

   const chosen=sizes.includes(selectedWorkload)?
     selectedWorkload:sizes[0];

   selectedWorkload=chosen;

   E("small","WORKLOAD INSPECTOR",inspector);

   E("h2",
     number(chosen,0)+" transactions",
     inspector
   );

   const workload=E(
     "div",null,inspector,"perf-controls"
   );

   for(const size of sizes){

     const button=E(
       "button",number(size,0),workload
     );

     button.classList.toggle(
       "active",chosen===size
     );

     button.onclick=()=>{

       selectedWorkload=size;
       draw();
     };
   }

   const original=before.get(chosen);
   const comparison=after.get(chosen);

   const table=E("table",null,inspector,"perf-table");

   const header=E("thead",null,table);
   const heading=E("tr",null,header);

   for(const label of [
     "Measurement","Baseline","Selected"
   ]){
     E("th",label,heading);
   }

   const body=E("tbody",null,table);

   for(const [name,key,unit] of [
     ["P50 latency","p50_ms","ms"],
     ["P95 latency","p95_ms","ms"],
     ["P99 latency","p99_ms","ms"],
     ["Throughput","throughput","tx/s"],
     ["Variability","variability_pct","%"]
   ]){

     const line=E("tr",null,body);

     E("td",name,line);

     E("td",
       number(original?.[key],4)+" "+unit,
       line
     );

     E("td",
       number(comparison?.[key],4)+" "+unit,
       line
     );
   }

   const memory=E("tr",null,body);

   E("td","Peak traced memory",memory);

   for(const item of [original,comparison]){

     E("td",
       typeof item?.peak_memory_bytes==="number"?
       number(item.peak_memory_bytes/1048576,4)+" MiB":
       "—",memory
     );
   }

   row(inspector,"Baseline correctness",
     original?.correctness);

   row(inspector,"Selected correctness",
     comparison?.correctness);

   row(inspector,"Selected repetitions",
     comparison?.repetitions);

   row(inspector,"Selected warmups",
     comparison?.warmups);

   row(inspector,"Source report",
     candidate.source);

   row(inspector,"Recorded report SHA-256",
     candidate.report_sha256);
 }

 select.onchange=draw;
 metric.onchange=draw;

 draw();

 const gates=E("section",null,panel,"perf-section");

 E("small","DETERMINISTIC REGRESSION GATES",gates);
 E("h2","Performance decisions",gates);

 for(const [key,value] of Object.entries(data.policy)){

   row(
     gates,
     key.replaceAll("_"," "),
     value+"%"
   );
 }

 for(const report of data.regressions){

   const detail=E("details",null,gates,"record");

   E("summary",
     report.label+" / "+report.status,
     detail
   );

   row(detail,"Findings",report.finding_count);

   row(detail,"Performance gate release eligibility",
     report.release_permitted===true?"Passed":
     report.release_permitted===false?"Denied":"Unknown"
   );

   for(const comparison of report.comparisons){

     E("h3",
       number(comparison.workload_size,0)+" transactions",
       detail
     );

     for(const change of comparison.changes){

       const item=E(
         "div",null,detail,"perf-change"
       );

       E("strong",change.metric,item);

       E("span",
         number(change.change_pct,2)+"%",
         item,
         change.exceeded?"perf-danger":"perf-neutral"
       );

       E("small",
         "Limit: "+change.threshold_pct+"%",
         item
       );

       E("small",
         change.exceeded?"EXCEEDED":"WITHIN LIMIT",
         item
       );
     }
   }

   for(const blocker of report.blocking_reasons){

     E("p",blocker,detail,"perf-danger");
   }

   row(detail,"Evidence source",report.source);
 }

 if(!data.regressions.length){

   E("p","No regression decisions exported.",gates);
 }

 E("p",
   "A passed performance gate alone does not "+
   "authorize release or deployment.",
   gates
 );

 const investigations=E(
   "section",null,panel,"perf-section"
 );

 E("small","ROOT-CAUSE INTELLIGENCE",investigations);
 E("h2","Git investigation evidence",investigations);

 for(const report of data.investigations){

   const detail=E(
     "details",null,investigations,"record"
   );

   E("summary",report.source,detail);

   for(const [key,value] of Object.entries(
     report.metadata
   )){

     row(detail,key.replaceAll("_"," "),String(value));
   }

   row(detail,"Evidence SHA-256",report.report_sha256);
 }

 if(!data.investigations.length){

   E("p",
     "No compatible investigation metadata was located. "+
     "The investigation engine remains available separately.",
     investigations
   );
 }

 const ask=E(
   "button","Investigate performance engine with AI",
   investigations
 );

 ask.onclick=()=>investigate(
   "Explain the CHRONOS benchmark engine, "+
   "regression thresholds and Git bisect investigation "+
   "logic. Cite source evidence and distinguish "+
   "performance eligibility from deployment authorization."
 );

};
