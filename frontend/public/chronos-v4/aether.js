"use strict";

const $=id=>document.getElementById(id);
const NS="http://www.w3.org/2000/svg";

const modules=[
    ["Overview","System overview","Observe live engineering signals.","M3 3H9V9H3ZM15 3H21V9H15ZM3 15H9V21H3ZM15 15H21V21H15Z"],
    ["Intelligence","Intelligence","Investigate source code with local AI.","M12 2V22M2 12H22M5 5L19 19M19 5L5 19"],
    ["Repository","Repository","Explore indexed source and project evidence.","M3 6H10L13 9H21V20H3Z"],
    ["Workflows","Workflows","Inspect governed engineering execution.","M5 4V20M5 8H16L20 12L16 16H5"],
    ["Security","Security","Inspect vulnerability and scanner evidence.","M12 2L21 6V12Q21 19 12 22Q3 19 3 12V6Z"],
    ["Performance","Performance","Inspect measured regression decisions.","M2 12H6L9 4L14 20L17 12H22"],
    ["Releases","Releases","Review artifacts and qualification decisions.","M12 2L22 7L12 12L2 7ZM2 12L12 17L22 12M2 17L12 22L22 17"],
    ["Remediation","Remediation","Review security remediation candidates.","M14 3L21 10L10 21H3V14Z"],
    ["Missions","Missions","Controlled engineering investigations.","M12 2L22 12L12 22L2 12ZM12 8V16M8 12H16"]
];

let project="";
let selected=1;
let active="Overview";
let generation=0;

function element(tag,text,parent,cls){
    const node=document.createElement(tag);
    if(text!==null)node.textContent=String(text);
    if(cls)node.className=cls;
    parent.append(node);
    return node;
}

function shape(parent,tag,attrs){
    const node=document.createElementNS(NS,tag);
    for(const [key,value] of Object.entries(attrs)){
        node.setAttribute(key,String(value));
    }
    parent.append(node);
    return node;
}

function icon(parent,path){
    const svg=shape(parent,"svg",{
        viewBox:"0 0 24 24",
        fill:"none",
        stroke:"currentColor",
        "stroke-width":1.3,
        "stroke-linecap":"round",
        "stroke-linejoin":"round"
    });

    shape(svg,"path",{d:path});
}

async function read(url){
    const response=await fetch(url,{
        cache:"no-store",
        signal:AbortSignal.timeout(15000)
    });

    if(!response.ok)throw Error("Request failed: "+response.status);

    return response.json();
}

function label(parent,x,y,text,size=11){
    const node=shape(parent,"text",{
        x,y,
        fill:"#a9bbc9",
        "font-size":size,
        "text-anchor":"middle"
    });

    node.textContent=text;
}

function choose(index){
    selected=index;

    $("node-index").textContent=
        String(index).padStart(2,"0")+" / ENGINEERING MODULE";

    $("node-name").textContent=modules[index][1];
    $("node-description").textContent=modules[index][2];

    document.querySelectorAll(".orbit-node").forEach(node=>{
        node.classList.toggle(
            "selected",
            Number(node.dataset.index)===index
        );
    });
}

function drawOrbit(){
    const svg=$("orbit");
    svg.replaceChildren();

    const center={x:320,y:235};

    for(const radius of [52,96,145,186]){
        shape(svg,"circle",{
            cx:center.x,cy:center.y,r:radius,
            fill:"none",
            stroke:"#7895aa",
            "stroke-opacity":.22,
            "stroke-width":.8
        });
    }

    for(const angle of [-35,35]){
        shape(svg,"ellipse",{
            cx:320,cy:235,rx:192,ry:71,
            transform:`rotate(${angle} 320 235)`,
            fill:"none",
            stroke:"#809db2",
            "stroke-opacity":.28,
            "stroke-width":.8
        });
    }

    for(const [radius,cls] of [
        [96,"spin-slow"],
        [145,"spin-reverse"]
    ]){
        const ring=shape(svg,"g",{class:cls});

        shape(ring,"circle",{
            cx:320,cy:235,r:radius,
            fill:"none",
            stroke:"#a1c7df",
            "stroke-opacity":.5,
            "stroke-dasharray":"2 18"
        });

        shape(ring,"circle",{
            cx:320+radius,cy:235,r:3.5,
            fill:"#d6e8f5"
        });
    }

    shape(svg,"circle",{
        cx:320,cy:235,r:35,
        fill:"#16232e",
        stroke:"#91b1c7",
        "stroke-width":1
    });

    label(svg,320,240,"AI",18);

    modules.slice(1).forEach((module,index)=>{

        const n=index+1;
        const angle=index*Math.PI/4-Math.PI/2;

        const x=320+172*Math.cos(angle);
        const y=235+172*Math.sin(angle);

        shape(svg,"line",{
            x1:320,y1:235,x2:x,y2:y,
            stroke:"#617b8d",
            "stroke-opacity":.32,
            "stroke-dasharray":"3 7"
        });

        const g=shape(svg,"g",{
            class:"orbit-node",
            tabindex:0,
            role:"button",
            "aria-label":module[1],
            "data-index":n
        });

        shape(g,"circle",{
            cx:x,cy:y,r:24,
            fill:"#131c25",
            stroke:"#668398"
        });

        shape(g,"path",{
            d:module[3],
            transform:`translate(${x-9},${y-9}) scale(.75)`,
            stroke:"#c4d9e7",
            fill:"none",
            "stroke-width":1.4
        });

        label(g,x,y+40,module[1],10);

        g.addEventListener("click",()=>choose(n));

        g.addEventListener("dblclick",()=>{
            navigate(module[0]);
        });

        g.addEventListener("keydown",event=>{
            if(event.key==="Enter"||event.key===" "){
                event.preventDefault();
                choose(n);
            }
        });
    });

    choose(selected);
}

const history={
    cpu:[],memory:[],gpu:[]
};

const metricElements={};

for(const [key,name] of [
    ["cpu","CPU utilization"],
    ["memory","Memory utilization"],
    ["gpu","GPU utilization"]
]){
    const row=element("div",null,$("metrics"),"metric");

    const top=element("div",null,row,"metric-top");

    element("span",name,top);

    const value=element("strong","—",top);

    const svg=shape(row,"svg",{
        viewBox:"0 0 300 50",
        preserveAspectRatio:"none"
    });

    const path=shape(svg,"path",{d:""});

    metricElements[key]={value,path};
}

let lastSample="";

function metric(key,value,fresh){
    const entry=metricElements[key];

    if(
        !fresh||
        typeof value!=="number"||
        !Number.isFinite(value)||
        value<0||value>100
    ){
        entry.value.textContent="—";
        entry.path.setAttribute("d","");
        return;
    }

    entry.value.textContent=value.toFixed(1)+"%";

    const values=history[key];

    values.push(value);

    if(values.length>90)values.shift();

    const points=values.map((v,i)=>{
        const x=i*300/Math.max(1,values.length-1);
        const y=48-v*.46;
        return `${i?"L":"M"}${x.toFixed(1)} ${y.toFixed(1)}`;
    }).join(" ");

    entry.path.setAttribute("d",points);
}

async function telemetry(){
    try{
        const data=await read("../chronos-v3/telemetry.json");

        const age=(Date.now()-Date.parse(data.sampled_at))/1000;

        const fresh=(
            data.schema_version===1&&
            Number.isFinite(age)&&
            age>=-5&&age<=20
        );

        $("connection").textContent=fresh?"CONNECTED":"STALE";
        $("connection").classList.toggle("live",fresh);

        $("freshness").textContent=fresh?"LIVE / WSL":"STALE";

        $("footer-status").textContent=fresh
            ?"LIVE SENSOR / "+Math.max(0,age).toFixed(1)+"S"
            :"TELEMETRY NOT CURRENT";

        if(fresh&&data.sampled_at===lastSample)return;

        lastSample=data.sampled_at;

        metric("cpu",data.cpu_percent,fresh);
        metric("memory",data.memory?.percent,fresh);
        metric("gpu",data.gpu?.[0]?.utilization_percent,fresh);

    }catch(error){
        $("connection").textContent="OFFLINE";
        $("connection").classList.remove("live");
        $("freshness").textContent="UNAVAILABLE";
        $("footer-status").textContent="SENSOR UNAVAILABLE";

        for(const key of Object.keys(metricElements)){
            metric(key,null,false);
        }
    }
}

async function releaseSignal(){
    const context=project;

    $("release-status").textContent="Awaiting evidence";
    $("release-description").textContent="";

    if(!context)return;

    try{
        const data=await read(
            "../chronos-v3/releases/"+encodeURIComponent(context)+".json"
        );

        if(project!==context)return;

        if(
            data.project_id!==context||
            data.deployment_authorized!==false
        )throw Error("Invalid evidence context");

        const candidate=data.applications?.[0];

        if(!candidate){
            $("release-status").textContent="No candidate";
            return;
        }

        const performance=candidate.performance?.status||"unverified";

        $("release-status").textContent=performance==="blocked"
            ?"Performance blocked"
            :performance==="passed"
                ?"Performance qualified"
                :"Awaiting qualification";

        $("release-status").style.color=performance==="blocked"
            ?"var(--amber)"
            :"var(--accent)";

        $("release-description").textContent=
            "Candidate "+candidate.application_id+
            " · Deployment unauthorized";

    }catch(error){
        if(project===context){
            $("release-status").textContent="Evidence unavailable";
        }
    }
}

for(const module of modules){
    const button=element("button",null,$("rail"),"rail-button");

    button.dataset.view=module[0];
    button.title=module[1];
    button.setAttribute("aria-label",module[1]);

    icon(button,module[3]);

    button.onclick=()=>navigate(module[0]);
}

function detailHeader(name,description){
    const detail=$("detail");

    detail.replaceChildren();

    const header=element("div",null,detail,"detail-header");
    const copy=element("div",null,header);

    element("small","ENGINEERING WORKSPACE",copy);
    element("h2",name,copy);
    element("p",description,copy);

    const back=element("button","← Overview",header);
    back.onclick=()=>navigate("Overview");

    return detail;
}

function evidenceRow(parent,title,data){
    const details=element("details",null,parent,"evidence-row");

    element("summary",title,details);

    element(
        "pre",
        JSON.stringify(data,null,2),
        details
    );
}

async function navigate(view,question=""){

    active=view;

    const request=++generation;

    document.querySelectorAll(".rail-button").forEach(node=>{
        node.classList.toggle("active",node.dataset.view===view);
    });

    $("overview").hidden=view!=="Overview";
    $("detail").hidden=view==="Overview";

    if(view==="Overview"){
        $("detail").replaceChildren();
        return;
    }

    const module=modules.find(item=>item[0]===view);

    const detail=detailHeader(module[1],module[2]);

    if(!project){
        element("p","Repository connection unavailable.",detail);
        return;
    }

    if(view==="Intelligence"){

        if(typeof window.renderIntelligence!=="function"){
            element("p","Intelligence module unavailable.",detail);
            return;
        }

        try{
            await window.renderIntelligence(detail,project);

            if(request!==generation)return;

            if(question){

                const input=detail.querySelector("textarea");

                if(input){
                    input.value=question;

                    input.dispatchEvent(new Event("input",{
                        bubbles:true
                    }));

                    input.focus();
                }
            }
        }catch(error){
            element("p",error.message,detail);
        }

        return;
    }

    const existing=element(
        "a",
        "Open complete V3 engineering workspace ↗",
        detail,
        "detail-link"
    );

    existing.href="../chronos-v3/index.html";

    const holder=element("div",null,detail,"evidence-list");

    const loading=element("p","Loading real engineering evidence...",holder);

    const routes={
        Repository:"repositories/"+project+".json",
        Security:"security/"+project+".json",
        Remediation:"remediation/"+project+".json",
        Releases:"releases/"+project+".json",
        Performance:"performance.json"
    };

    try{
        let data;

        if(routes[view]){

            if(view==="Performance"&&project!=="98dcc8bfc8c7c70d"){
                loading.textContent="No CHRONOS performance evidence for this repository.";
                return;
            }

            data=await read("../chronos-v3/"+routes[view]);

        }else{

            data=await read(
                "/api/v2/workspace?project_id="+encodeURIComponent(project)
            );
        }

        if(request!==generation)return;

        if(
            data.project_id!==undefined&&
            data.project_id!==project
        )throw Error("Evidence project mismatch");

        if(data.deployment_authorized===true){
            throw Error("Unexpected deployment authorization");
        }

        holder.replaceChildren();

        for(const [key,value] of Object.entries(data)){

            if(Array.isArray(value)){

                const heading=element(
                    "h3",
                    key.replaceAll("_"," ")+" · "+value.length,
                    holder
                );

                for(const item of value.slice(0,30)){

                    const name=typeof item==="object"&&item
                        ?item.application_id||item.release_id||
                         item.workflow_id||item.path||item.name||
                         item.status||key
                        :String(item);

                    evidenceRow(holder,name,item);
                }

            }else if(value!==null&&typeof value==="object"){

                evidenceRow(holder,key,value);

            }else{

                element(
                    "p",
                    key.replaceAll("_"," ")+": "+String(value),
                    holder
                );
            }
        }

    }catch(error){

        if(request===generation){
            loading.textContent=error.message;
        }
    }
}

$("home").onclick=()=>navigate("Overview");

$("open-node").onclick=()=>navigate(modules[selected][0]);

$("composer").onsubmit=event=>{
    event.preventDefault();

    const question=$("question").value.trim();

    if(question)navigate("Intelligence",question);
};

$("project").onchange=()=>{
    project=$("project").value;

    $("context").textContent=
        "WORKSPACE / "+
        $("project").selectedOptions[0].textContent.toUpperCase();

    releaseSignal();
    navigate(active);
};

function renderCommands(){
    const query=$("search").value.toLowerCase();

    $("results").replaceChildren();

    for(const module of modules.filter(item=>
        item[1].toLowerCase().includes(query)
    )){

        const button=element(
            "button",null,$("results"),"command-item"
        );

        element("span",module[1],button);
        element("small","OPEN ↗",button);

        button.onclick=()=>{
            $("palette").close();
            navigate(module[0]);
        };
    }
}

function openPalette(){
    if($("palette").open)return;

    $("search").value="";

    renderCommands();

    $("palette").showModal();

    $("search").focus();
}

$("command").onclick=openPalette;
$("close-palette").onclick=()=>$("palette").close();
$("search").oninput=renderCommands;

document.addEventListener("keydown",event=>{
    if(
        (event.ctrlKey||event.metaKey)&&
        event.key.toLowerCase()==="k"
    ){
        event.preventDefault();

        if($("palette").open)$("palette").close();
        else openPalette();
    }

    if(event.key==="Enter"&&$("palette").open&&
        document.activeElement===$("search")){
        $("results").querySelector("button")?.click();
    }
});

function clock(){
    $("clock").textContent=new Date().toLocaleTimeString([],{
        hour:"2-digit",
        minute:"2-digit"
    });
}

async function initialize(){
    drawOrbit();
    navigate("Overview");

    clock();
    setInterval(clock,1000);

    async function poll(){
        await telemetry();
        setTimeout(poll,3000);
    }

    poll();

    try{

        const data=await read("/api/v2/workspace");

        const projects=data.projects||[];

        for(const item of projects){

            if(!/^[a-f0-9]{16}$/.test(item.id))continue;

            const option=element("option",item.name,$("project"));
            option.value=item.id;
        }

        project=$("project").value;

        $("context").textContent=
            "WORKSPACE / "+
            ($("project").selectedOptions[0]?.textContent||"LOCAL").toUpperCase();

        releaseSignal();
        setInterval(releaseSignal,15000);

    }catch(error){
        $("context").textContent="WORKSPACE / UNAVAILABLE";
    }
}

initialize();
