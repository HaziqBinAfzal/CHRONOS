"use strict";

window.renderObservatory = function(area) {

 const panel=document.createElement("section");
 panel.className="observatory";
 area.append(panel);

 const history={
   cpu:[],gpu:[],memory:[],vram:[]
 };

 let selected="CPU",stopped=false;
 let lastSample=null,lastTime="";
 let pollTimer=null;

 function element(tag,value,parent,cls){
   const e=document.createElement(tag);
   if(value!==null)e.textContent=value;
   if(cls)e.className=cls;
   parent.append(e);
   return e;
 }

 const heading=element("div",null,panel,"obs-heading");

 const title=element("div",null,heading);
 element("small","INFRASTRUCTURE / LIVE OBSERVATORY",title);
 element("h2","Systems in motion.",title);

 const freshness=element("small","Connecting sensor",heading);

 const layout=element("div",null,panel,"obs-layout");
 const topology=element("div",null,layout,"obs-topology");
 const charts=element("div",null,layout,"obs-charts");

 const svg=document.createElementNS(
   "http://www.w3.org/2000/svg","svg"
 );

 svg.setAttribute("viewBox","0 0 480 420");
 svg.setAttribute("aria-label","Logical host component topology");
 topology.append(svg);

 const controls=element("div",null,topology,"obs-controls");

 const inspector=element("div",null,topology,"obs-inspector");

 const metrics=[
   ["cpu","CPU utilization"],
   ["gpu","GPU utilization"],
   ["memory","Memory utilization"],
   ["vram","GPU memory"]
 ];

 const chartMap={};

 for(const [key,label] of metrics){

   const row=element("section",null,charts,"obs-chart");

   const bar=element("div",null,row,"obs-heading");

   element("span",label,bar);

   const value=element("strong","—",bar);

   const chart=document.createElementNS(
     "http://www.w3.org/2000/svg","svg"
   );

   chart.setAttribute("viewBox","0 0 300 65");
   chart.setAttribute("preserveAspectRatio","none");

   row.append(chart);
   chartMap[key]={value,chart};
 }

 const bottom=element("div",null,panel,"obs-bottom");

 const serviceArea=element("section",null,bottom);
 const containerArea=element("section",null,bottom);

 function shape(parent,tag,attributes){
   const item=document.createElementNS(
     "http://www.w3.org/2000/svg",tag
   );

   for(const [k,v] of Object.entries(attributes)){
     item.setAttribute(k,v);
   }

   parent.append(item);
   return item;
 }

 function label(parent,x,y,value,size=12){
   const node=shape(parent,"text",{
     x,y,fill:"#b9c9c0",
     "font-size":size,
     "text-anchor":"middle"
   });

   node.textContent=value;
   return node;
 }

 function percent(value){
   return typeof value==="number" &&
     Number.isFinite(value)
     ? value.toFixed(1)+"%"
     : "Unavailable";
 }

 function gib(value){
   return typeof value==="number"
     ? (value/1073741824).toFixed(2)+" GiB"
     : "Unavailable";
 }

 function details(sample){
   inspector.replaceChildren();
   element("small","SELECTED COMPONENT",inspector);
   element("h3",selected,inspector);

   if(!sample){
     element("p","Awaiting current measurement.",inspector);
     return;
   }

   const gpu=sample.gpu?.[0];

   const values={
     CPU:[
       "Utilization: "+percent(sample.cpu_percent),
       "Logical processors: "+sample.logical_cpus,
       "Scope: WSL Linux host"
     ],
     GPU:[
       gpu?.name||"GPU sensor unavailable",
       "Utilization: "+percent(gpu?.utilization_percent),
       "Temperature: "+(
         typeof gpu?.temperature_c==="number"
         ? gpu.temperature_c+" °C"
         : "Unavailable"
       )
     ],
     Memory:[
       "Used: "+gib(sample.memory?.used_bytes),
       "Total: "+gib(sample.memory?.total_bytes)
     ],
     Docker:[
       "Containers observed: "+
       (sample.docker?.length??"Unavailable")
     ],
     Storage:[
       "Used: "+gib(sample.disk?.used_bytes),
       "Total: "+gib(sample.disk?.total_bytes)
     ],
     Services:[
       "TCP reachable: "+
       sample.services.filter(s=>s.tcp_reachable).length+
       " / "+sample.services.length,
       "TCP reachability is not application health."
     ]
   };

   for(const value of values[selected]||[]){
     element("p",value,inspector);
   }
 }

 const nodes=[
   "CPU","GPU","Memory",
   "Docker","Storage","Services"
 ];

 function topologyDraw(sample){
   svg.replaceChildren();

   for(const r of [64,101,140,174]){
     shape(svg,"circle",{
       cx:240,cy:205,r,
       fill:"none",
       stroke:"#40554c",
       "stroke-width":.7,
       "stroke-dasharray":"2 6"
     });
   }

   for(let i=0;i<72;i++){
     const a=i*Math.PI/36;

     shape(svg,"line",{
       x1:240+177*Math.cos(a),
       y1:205+177*Math.sin(a),
       x2:240+184*Math.cos(a),
       y2:205+184*Math.sin(a),
       stroke:"#64796d",
       "stroke-width":i%6===0?1.2:.5
     });
   }

   const points=nodes.map((name,i)=>{
     const a=-Math.PI/2+i*Math.PI/3;

     return {
       name,
       x:240+140*Math.cos(a),
       y:205+140*Math.sin(a)
     };
   });

   for(const p of points){
     shape(svg,"line",{
       x1:240,y1:205,x2:p.x,y2:p.y,
       stroke:p.name===selected?"#b1c9ba":"#506259",
       "stroke-dasharray":"3 5"
     });
   }

   shape(svg,"circle",{
     cx:240,cy:205,r:52,
     fill:"#1c2925",stroke:"#92aa9c"
   });

   label(svg,240,202,"CHRONOS",15);
   label(svg,240,220,"LOCAL HOST",8);

   for(const p of points){

     const g=shape(svg,"g",{
       role:"button",tabindex:0,
       "aria-label":p.name,
       "aria-pressed":String(p.name===selected),
       class:"obs-node"
     });

     const available=sample&&({
       CPU:sample.cpu_percent!==null,
       GPU:Array.isArray(sample.gpu)&&sample.gpu.length>0,
       Memory:!!sample.memory,
       Docker:Array.isArray(sample.docker),
       Storage:!!sample.disk,
       Services:Array.isArray(sample.services)
     })[p.name];

     shape(g,"circle",{
       cx:p.x,cy:p.y,r:31,
       fill:p.name===selected?"#3a5146":"#192522",
       stroke:available?"#9cb7a6":"#59675f",
       "stroke-width":p.name===selected?1.8:1
     });

     shape(g,"circle",{
       cx:p.x,cy:p.y,r:24,
       fill:"none",stroke:"#657d70",
       "stroke-width":.6
     });

     label(g,p.x,p.y+4,p.name,10);

     const select=()=>{
       selected=p.name;
       topologyDraw(lastSample);
       details(lastSample);
       controls.querySelectorAll("button").forEach(
         button=>button.classList.toggle(
           "active",button.textContent===selected
         )
       );
     };

     g.addEventListener("click",select);

     g.addEventListener("keydown",event=>{
       if(event.key==="Enter"||event.key===" "){
         event.preventDefault();select();
       }
     });
   }
 }

 for(const name of nodes){
   const button=element("button",name,controls);

   button.classList.toggle("active",name===selected);

   button.onclick=()=>{
     selected=name;
     topologyDraw(lastSample);
     details(lastSample);
     controls.querySelectorAll("button").forEach(
       b=>b.classList.toggle("active",b===button)
     );
   };
 }

 function chartDraw(key,value){
   const {chart,value:display}=chartMap[key];

   display.textContent=percent(value);
   chart.replaceChildren();

   for(const y of [5,20,35,50,64]){
     shape(chart,"path",{
       d:`M0 ${y}H300`,
       stroke:"#34443d",
       "stroke-width":.5
     });
   }

   let path="",previous=false;

   history[key].forEach((sample,i)=>{
     if(typeof sample!=="number"){
       previous=false;return;
     }

     const x=history[key].length===1
       ? 150
       : i*300/(history[key].length-1);

     const y=60-Math.max(0,Math.min(100,sample))*.55;

     path+=`${previous?"L":"M"}${x} ${y} `;
     previous=true;
   });

   shape(chart,"path",{
     d:path,fill:"none",
     stroke:"#a4c4b1",
     "stroke-width":1.7,
     "vector-effect":"non-scaling-stroke"
   });

   if(history[key].length===1&&typeof value==="number"){
     shape(chart,"circle",{
       cx:150,
       cy:60-Math.max(0,Math.min(100,value))*.55,
       r:2,fill:"#a4c4b1"
     });
   }
 }

 function show(sample){

   lastSample=sample;

   const gpu=sample?.gpu?.[0];

   const current={
     cpu:sample?.cpu_percent??null,
     gpu:gpu?.utilization_percent??null,
     memory:sample?.memory?.percent??null,
     vram:gpu?.memory_total_mib>0&&
          typeof gpu.memory_used_mib==="number"
       ? gpu.memory_used_mib/gpu.memory_total_mib*100
       : null
   };

   if(sample&&sample.sampled_at!==lastTime){
     lastTime=sample.sampled_at;

     for(const [key,value] of Object.entries(current)){
       history[key].push(value);

       if(history[key].length>80)history[key].shift();
     }
   }

   for(const [key,value] of Object.entries(current)){
     chartDraw(key,value);
   }

   topologyDraw(sample);
   details(sample);

   serviceArea.replaceChildren();
   containerArea.replaceChildren();

   element("h3","Service reachability",serviceArea);
   element("h3","Container runtime",containerArea);

   if(!sample){
     element("p","Current sample unavailable.",serviceArea);
     element("p","Current sample unavailable.",containerArea);
     return;
   }

   for(const service of sample.services){
     const row=element("div",null,serviceArea,"obs-row");

     element("span",service.name,row);

     element("small",
       service.tcp_reachable?"TCP REACHABLE":"UNREACHABLE",
       row,
       service.tcp_reachable?"obs-good":"obs-warning"
     );
   }

   if(!Array.isArray(sample.docker)){
     element("p","Docker sensor unavailable.",containerArea);

   }else if(!sample.docker.length){
     element("p","No containers observed.",containerArea);

   }else{
     for(const container of sample.docker){
       const row=element("div",null,containerArea,"obs-row");

       element("span",container.name||"Unnamed",row);
       element("small",container.status||"Unknown",row);
     }
   }
 }

 async function poll(){
   if(!panel.isConnected){
     stopped=true;return;
   }

   try{
     const response=await fetch(
       "./telemetry.json",
       {
         cache:"no-store",
         signal:AbortSignal.timeout(8000)
       }
     );

     if(!response.ok)throw Error("Sensor unavailable");

     const sample=await response.json();

     const age=Date.now()-Date.parse(sample.sampled_at);

     if(sample.schema_version!==1||
        !Number.isFinite(age)||
        age< -5000||
        age>20000||
        !Array.isArray(sample.services)){
       throw Error("Stale or invalid telemetry");
     }

     if(!panel.isConnected)return;

     freshness.textContent=
       "LIVE / "+new Date(sample.sampled_at).toLocaleTimeString();

     show(sample);

   }catch(error){
     freshness.textContent="OFFLINE / "+error.message;
     show(null);
   }

   if(!stopped&&panel.isConnected){
     pollTimer=setTimeout(poll,3000);
   }
 }

 show(null);
 poll();
};
