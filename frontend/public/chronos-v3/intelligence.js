"use strict";

(() => {

const STORAGE_NAMESPACE="chronos.intelligence.v3";
const sessions=new Map();
const pending=new Map();

let persistent=true;
let storageError="";

function load(){
  try{
    const raw=JSON.parse(
      localStorage.getItem(STORAGE_NAMESPACE)||"{}"
    );

    for(const [project,records] of Object.entries(raw)){
      if(/^[a-f0-9]{16}$/.test(project)&&
         Array.isArray(records)){
        sessions.set(project,records.slice(0,30));
      }
    }
  }catch{
    persistent=false;
    storageError="Browser storage unavailable or invalid.";
  }
}

function save(){
  try{
    localStorage.setItem(
      STORAGE_NAMESPACE,JSON.stringify(Object.fromEntries(sessions))
    );
    persistent=true;
    storageError="";
  }catch{
    persistent=false;
    storageError="Storage limit reached. Export important conversations.";
  }
}

load();

function E(tag,value,parent,cls){
  const node=document.createElement(tag);
  if(value!==null)node.textContent=String(value);
  if(cls)node.className=cls;
  parent.append(node);
  return node;
}

function list(project){
  if(!sessions.has(project))sessions.set(project,[]);
  return sessions.get(project);
}

function create(project){
  const records=list(project);

  if(records.length>=30){
    throw Error("Session limit reached. Remove an older session.");
  }

  const session={
    id:crypto.randomUUID(),
    title:"New investigation",
    created_at:new Date().toISOString(),
    messages:[]
  };

  records.unshift(session);
  save();
  return session;
}

function pause(ms){
  return new Promise(resolve=>setTimeout(resolve,ms));
}

function download(session){
  const blob=new Blob(
    [JSON.stringify(session,null,2)],
    {type:"application/json"}
  );

  const url=URL.createObjectURL(blob);
  const link=document.createElement("a");
  link.href=url;
  link.download="chronos-conversation-"+session.id+".json";

  document.body.append(link);
  link.click();
  link.remove();

  setTimeout(()=>URL.revokeObjectURL(url),1000);
}


const renderListeners=new Map();
const drafts=new Map();

function notify(project){
  const listener=renderListeners.get(project);
  if(listener)listener();
}

function normalizeEvidence(value){

  if(Array.isArray(value)){
    return value.filter(item=>
      item &&
      typeof item==="object" &&
      !Array.isArray(item)
    ).slice(0,36);
  }

  if(!value || typeof value!=="object")return [];

  return Object.entries(value)
    .filter(([id,item])=>
      /^E[0-9]+$/.test(id) &&
      item &&
      typeof item==="object" &&
      !Array.isArray(item)
    )
    .slice(0,36)
    .map(([id,item])=>({...item,id}));
}

function applyResult(project,message,result){

  if(
    result.job_id!==message.job_id ||
    result.project_id!==project ||
    result.action!=="ask" ||
    result.deployment_authorized!==false
  ){
    throw Error("Investigation identity or authorization mismatch");
  }

  if(["failed","interrupted"].includes(result.status)){
    message.status="error";
    message.answer=result.message||"Investigation did not complete";
    return true;
  }

  if(result.status!=="completed"){

    if(!["queued","running"].includes(result.status)){
      throw Error("Invalid server job status");
    }

    message.status=result.status;
    return false;
  }

  const envelope=result.result;
  const data=envelope?.data;

  if(
    envelope?.project_id!==project ||
    envelope?.action!=="ask" ||
    envelope?.deployment_authorized!==false ||
    data?.project_id!==project ||
    data.authoritative!==false ||
    typeof data.answer?.answer!=="string" ||
    data.freshness?.post_investigation_verified!==true
  ){
    throw Error("Investigation result context mismatch");
  }

  message.answer=data.answer.answer;

  message.citations=Array.isArray(data.citations)?
    data.citations.slice(0,20):[];

  message.evidence=normalizeEvidence(data.evidence);

  message.decision=data.answer.status;
  message.model=data.model||null;
  message.query_id=data.query_id||null;
  message.source_fingerprint=data.source_fingerprint||null;
  message.authoritative=false;
  message.status="completed";

  return true;
}

async function monitorJob(project,message,api){

  const deadline=Date.now()+300000;

  while(Date.now()<deadline){

    const previous=message.status;

    const result=await api(
      "/api/v2/jobs/"+message.job_id
    );

    const finished=applyResult(
      project,message,result
    );

    if(finished || previous!==message.status){
      save();
      notify(project);
    }

    if(finished)return;

    await pause(1200);
  }

  throw Error(
    "Monitoring timeout. Reopen Intelligence to recover the job."
  );
}

async function recoverJobs(project,api){

  if(pending.size)return;

  let changed=false;

  for(const session of list(project)){

    if(!Array.isArray(session.messages))continue;

    for(const message of session.messages){

      if(![
        "submitting","queued","running","interrupted"
      ].includes(message.status))continue;

      if(!/^[a-f0-9]{32}$/.test(message.job_id||"")){

        message.status="error";
        message.answer=
          "No server job ID was recorded. "+
          "Submit a new investigation if needed.";

        changed=true;
        continue;
      }

      pending.set(project,session.id);
      notify(project);

      try{
        await monitorJob(project,message,api);
      }catch(error){
        message.status="interrupted";
        message.answer=
          "Recovery unavailable: "+error.message+
          ". Reopen Intelligence to retry.";
      }finally{
        pending.delete(project);
        save();
        notify(project);
      }

      return;
    }
  }

  if(changed){
    save();
    notify(project);
  }
}

async function investigate(
  project,session,question,api,update
){

  if(pending.size)return;

  if(session.messages.length>=50){
    throw Error("Conversation limit reached. Start a new session.");
  }

  pending.set(project,session.id);

  const previous=session.messages
    .filter(m=>m.status==="completed")
    .at(-1);

  const contextual=!!previous;

  let query=question;

  if(previous){

    const prefix=
      "Previous question: "+
      previous.question.slice(0,180)+
      "\nPrevious advisory answer: "+
      previous.answer.slice(0,220)+
      "\nTreat prior answers as unverified context. "+
      "Verify against current source evidence.\n"+
      "Follow-up: ";

    query=prefix+question.slice(
      0,Math.max(0,1000-prefix.length)
    );
  }

  const message={
    id:crypto.randomUUID(),
    question,
    submitted_query:query,
    contextual,
    status:"submitting",
    created_at:new Date().toISOString(),
    answer:"",
    citations:[],
    evidence:[],
    authoritative:false
  };

  session.messages.push(message);

  if(session.messages.length===1){
    session.title=question.slice(0,65);
  }

  save();
  update();

  try{

    const job=await api("/api/v2/jobs",{
      action:"ask",
      project_id:project,
      question:query
    });

    if(!/^[a-f0-9]{32}$/.test(job.job_id)){
      throw Error("Invalid job identifier");
    }

    if(
      job.project_id!==project ||
      job.action!=="ask" ||
      job.deployment_authorized!==false
    ){
      throw Error("Server job context mismatch");
    }

    message.job_id=job.job_id;
    save();

    await monitorJob(project,message,api);

  }catch(error){

    message.status=message.job_id?
      "interrupted":"error";
    message.answer=error.message;

  }finally{

    pending.delete(project);
    save();
    notify(project);
  }
}

const activeSessions=new Map();

window.renderPersistentIntelligence=function(
  area,project,api
){

  const panel=E("section",null,area,"ai-studio");

  const sidebar=E("aside",null,panel,"ai-sessions");
  const main=E("section",null,panel,"ai-conversation");

  let selected=activeSessions.get(project);

  if(!list(project).some(s=>s.id===selected)){
    selected=list(project)[0]?.id;
  }

  if(!selected){
    selected=create(project).id;
  }

  activeSessions.set(project,selected);

  let searchText="";

  renderListeners.set(project,render);

  function render(){

    if(!panel.isConnected)return;

    const expanded=new Set(
      Array.from(
        panel.querySelectorAll("details[open][data-evidence-id]")
      ).map(node=>node.dataset.evidenceId)
    );

    sidebar.replaceChildren();
    main.replaceChildren();

    E("small","INVESTIGATION SESSIONS",sidebar);

    const add=E("button","New conversation",sidebar);

    add.onclick=()=>{
      try{
        selected=create(project).id;
        activeSessions.set(project,selected);
        render();
      }catch(error){
        alert(error.message);
      }
    };

    const filter=E("input",null,sidebar);
    filter.placeholder="Search conversations";
    filter.value=searchText;

    const records=E("div",null,sidebar,"ai-session-list");

    function drawSessions(){

      records.replaceChildren();

      const query=filter.value.toLowerCase();

      for(const session of list(project)){

        if(!session.title.toLowerCase().includes(query)&&
           !session.messages.some(m=>
             String(m.question||"").toLowerCase().includes(query)
           )){
          continue;
        }

        const button=E("button",session.title,records);

        button.classList.toggle(
          "active",session.id===selected
        );

        button.onclick=()=>{
          selected=session.id;
          activeSessions.set(project,selected);
          render();
        };
      }
    }

    filter.oninput=()=>{
      searchText=filter.value;
      drawSessions();
    };
    drawSessions();

    const session=list(project).find(
      item=>item.id===selected
    );

    if(!session)return;

    const heading=E("div",null,main,"ai-heading");

    const headingText=E("div",null,heading);

    E("small","CHRONOS / LOCAL INTELLIGENCE",headingText);
    E("h2","Engineering intelligence.",headingText);

    const tools=E("div",null,heading,"ai-tools");

    const exp=E("button","Export",tools);
    exp.onclick=()=>download(session);

    const remove=E("button","Delete",tools);

    remove.disabled=pending.get(project)===session.id;

    remove.onclick=()=>{

      if(!confirm("Delete this local conversation?"))return;

      sessions.set(
        project,list(project).filter(
          item=>item.id!==session.id
        )
      );

      selected=list(project)[0]?.id||create(project).id;
      activeSessions.set(project,selected);

      save();
      render();
    };

    E("small",
      persistent?
      "LOCAL BROWSER HISTORY / ADVISORY INTELLIGENCE":
      storageError,
      main
    );

    const feed=E("div",null,main,"ai-feed");

    if(!session.messages.length){

      const welcome=E("div",null,feed,"ai-welcome");

      const orb=E("div",null,welcome,"ai-orb");

      E("span","CHRONOS",orb);

      E("h2","What would you like to investigate?",welcome);

      E("p",
        "Explore repository architecture, security boundaries, "+
        "engineering decisions and source evidence.",
        welcome
      );
    }

    for(const message of session.messages){

      const item=E("article",null,feed,"ai-message");

      E("small","YOUR INVESTIGATION",item);
      E("h3",message.question,item);

      E("small","CHRONOS / "+message.status,item);

      E("div",
        message.answer||
        "No completed answer available.",
        item,"ai-answer"
      );

      if(message.contextual){
        E("small",
          "Previous completed turn supplied as bounded context.",
          item
        );
      }

      if(message.citations?.length||
         message.evidence?.length){

        const drawer=E("details",null,item,"ai-evidence");

        drawer.dataset.evidenceId=message.id+":drawer";
        drawer.open=expanded.has(drawer.dataset.evidenceId);

        E("summary","Source citations and evidence",drawer);

        for(const citation of message.citations||[]){

          E("p",
            typeof citation==="string"?
            citation:JSON.stringify(citation),
            drawer
          );
        }

        for(const [index,evidence] of
          normalizeEvidence(message.evidence).entries()){

          const source=E("details",null,drawer);

          source.dataset.evidenceId=
            message.id+":"+index;

          source.open=expanded.has(
            source.dataset.evidenceId
          );

          E("summary",
            [
              evidence.id,
              evidence.path,
              evidence.start_line?
                "L"+evidence.start_line+
                "-"+evidence.end_line:null
            ].filter(Boolean).join(" / ")||
              "Source evidence",
            source
          );

          E("pre",
            JSON.stringify(evidence,null,2),
            source
          );
        }
      }

      if(message.source_fingerprint){
        E("small",
          "SOURCE / "+message.source_fingerprint,
          item
        );
      }
    }

    const form=E("form",null,main,"ai-composer");

    const input=E("textarea",null,form);

    input.placeholder="Ask about the selected repository...";

    input.maxLength=session.messages.some(
      m=>m.status==="completed"
    )?450:1000;

    input.required=true;

    const draftId=project+":"+session.id;

    input.value=drafts.get(draftId)||"";

    input.oninput=()=>{
      drafts.set(draftId,input.value);
    };

    const send=E(
      "button",
      pending.size?"Investigation running":"Investigate",
      form,"primary"
    );

    send.disabled=pending.size>0;

    form.onsubmit=async event=>{

      event.preventDefault();

      const question=input.value.trim();

      if(!question||pending.size)return;

      try{

        drafts.delete(draftId);

        await investigate(
          project,session,question,api,render
        );

      }catch(error){
        alert(error.message);
      }
    };
  }

  render();

  Promise.resolve().then(()=>
    recoverJobs(project,api)
  ).catch(error=>console.warn(
    "Investigation recovery:",error.message
  ));

  const watcher=setInterval(()=>{

    if(!panel.isConnected){
      clearInterval(watcher);

      if(renderListeners.get(project)===render){
        renderListeners.delete(project);
      }

      return;
    }

    const submit=panel.querySelector(
      ".ai-composer button"
    );

    if(submit){
      submit.disabled=pending.size>0;
      submit.textContent=pending.size?
        "Investigation running":"Investigate";
    }

  },1000);

};

})();
