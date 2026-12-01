"use strict";

const $=id=>document.getElementById(id);

const DEFAULT_QUESTION=
    "Analyze this repository's architecture, security controls, "+
    "engineering weaknesses and release readiness. "+
    "Provide concrete findings and recommendations.";

let activeJob=null;
let project=null;
let busy=false;
let previousQuestion="";
let hasSource=false;

const SESSION="chronos.intelligence.session.v1";

function element(tag,text,parent,cls){

    const node=document.createElement(tag);

    if(text!==null)node.textContent=String(text);

    if(cls)node.className=cls;

    parent.append(node);

    return node;
}

async function api(path,payload){

    const options={
        cache:"no-store",
        signal:AbortSignal.timeout(20000)
    };

    if(payload!==undefined){

        options.method="POST";
        options.headers={"Content-Type":"application/json"};
        options.body=JSON.stringify(payload);
    }

    const response=await fetch(path,options);

    const data=await response.json();

    if(!response.ok){
        throw Error(data.error||"Request failed");
    }

    return data;
}

function message(role,text){

    const node=element(
        "article",null,$("messages"),
        "message "+role.toLowerCase()
    );

    element("small",role.toUpperCase(),node);
    element("p",text,node);

    return node;
}

function error(text){
    $("error").textContent=text;
}

function setBusy(value){

    busy=value;

    $("reset").disabled=value;

    document.querySelectorAll(
        "button[type=submit]"
    ).forEach(button=>button.disabled=value);
}

function showConversation(name){

    $("welcome").hidden=true;
    $("conversation").hidden=false;

    $("session-name").textContent=name;
}

function stages(items){

    $("stages").replaceChildren();

    const latest=new Map();

    for(const item of items){
        latest.set(item.name,item.status);
    }

    for(const [name,status] of latest){

        const row=element(
            "div",null,$("stages"),
            "stage "+status
        );

        element("span",name,row);
        element("span",status.toUpperCase(),row);
    }
}

function evidence(parent,title,value){

    const details=element("details",null,parent);

    element("summary",title,details);

    element(
        "pre",
        typeof value==="string"
            ?value
            :JSON.stringify(value,null,2),
        details
    );
}


function inlineText(parent,value){

    const tokens=String(value).split(
        /(\*\*[^*\n]+\*\*|`[^`\n]+`)/g
    );

    for(const token of tokens){

        if(token.startsWith("**")&&token.endsWith("**")){

            element("strong",token.slice(2,-2),parent);

        }else if(token.startsWith("`")&&token.endsWith("`")){

            element("code",token.slice(1,-1),parent);

        }else{

            parent.append(document.createTextNode(token));
        }
    }
}

function formattedAnswer(parent,value){

    const container=element("div",null,parent,"formatted-answer");

    let codeLines=null;

    for(const line of String(value).split("\n")){

        if(line.startsWith("```")){

            if(codeLines===null){

                codeLines=[];

            }else{

                element("pre",codeLines.join("\n"),container);

                codeLines=null;
            }

            continue;
        }

        if(codeLines!==null){

            codeLines.push(line);
            continue;
        }

        const clean=line.trim();

        if(!clean)continue;

        let node;

        if(/^#{1,6}\s/.test(clean)){

            node=element("h3",null,container);

            inlineText(node,clean.replace(/^#+\s+/,""));

        }else if(/^\*\*[^*]+\*\*$/.test(clean)){

            element("h3",clean.slice(2,-2),container);

        }else if(/^[-*]\s/.test(clean)){

            node=element("div",null,container,"answer-bullet");

            inlineText(node,clean.slice(2));

        }else{

            node=element("p",null,container);

            inlineText(node,clean);
        }
    }

    if(codeLines!==null){

        element("pre",codeLines.join("\n"),container);
    }
}

function renderSynthesis(parent,data){

    if(!data)return;

    if(data.status==="unavailable"){

        element("p",data.reason,parent);

        return;
    }

    if(
        data.project_id!==project||
        data.deployment_authorized!==false||
        data.automatic_changes_applied!==false
    ){
        throw Error("Invalid synthesis identity");
    }

    const block=element("section",null,parent,"synthesis");

    element("small","VERIFIED SECURITY EVIDENCE",block);

    element(
        "h3",
        data.finding_count+" security findings",
        block
    );

    element(
        "p",
        data.analyzed_count+" findings have evidence-linked "+
        "advisories. Findings are not confirmed exploits.",
        block
    );

    const distribution=element(
        "div",null,block,"severity-distribution"
    );

    for(const severity of [
        "critical","high","medium","low","info","unknown"
    ]){

        const count=data.severity_counts[severity]||0;

        if(!count)continue;

        const item=element(
            "div",null,distribution,"severity "+severity
        );

        element("strong",count,item);
        element("small",severity.toUpperCase(),item);
    }

    for(const finding of data.findings){

        const card=element(
            "details",null,block,"security-finding"
        );

        const heading=element("summary",null,card);

        element(
            "span",
            finding.severity.toUpperCase(),
            heading,
            "severity-label "+finding.severity
        );

        element(
            "span",
            finding.id+" · "+(finding.rule||"Scanner finding"),
            heading
        );

        const location=finding.path+
            (finding.line?":"+finding.line:"");

        element("pre",location,card);

        for(const [label,value] of [
            ["Finding",finding.summary],
            ["Potential impact",finding.impact],
            ["Recommended action",finding.recommendation],
            ["Analysis status",finding.analysis_status],
            ["Classification",finding.classification]
        ]){

            element("small",label.toUpperCase(),card);
            formattedAnswer(card,value||"Not established");
        }

        if(finding.package){

            element(
                "p",
                finding.package+" · installed "+
                (finding.installed_version||"unknown")+
                " · reported fix "+
                (finding.fixed_version||"not established"),
                card
            );
        }

        if(finding.validation_steps?.length){

            element("small","VALIDATION STEPS",card);

            for(const step of finding.validation_steps){

                element("p",step,card);
            }
        }
    }

    element("h3","Recommended next actions",block);

    for(const action of data.recommended_actions){

        const item=element("div",null,block,"action-item");

        element("small",action.priority.toUpperCase(),item);

        element("p",action.action,item);

        element(
            "small",
            "EVIDENCE: "+action.evidence.join(", "),
            item
        );
    }

    evidence(
        block,
        "Evidence limitations",
        data.limitations.join("\n")
    );
}

function renderAnswer(parent,analysis){

    const answer=analysis.answer;

    formattedAnswer(
        parent,
        answer?.answer||"No supported answer available."
    );

    const citations=analysis.citations||[];

    if(citations.length){

        const group=element("details",null,parent);

        element(
            "summary",
            citations.length+" source references",
            group
        );

        for(const citation of citations){

            const title=
                citation.id+" · "+citation.path+
                ":"+citation.start_line+
                "–"+citation.end_line;

            const excerpt=analysis.evidence?.[citation.id];

            evidence(
                group,
                title,
                excerpt?.source||excerpt||citation
            );
        }
    }

    if(analysis.limitations?.length){
        evidence(
            parent,
            "Analysis limitations",
            analysis.limitations.join("\n")
        );
    }
}


function renderSpecialists(parent,data){

    if(!data)return;

    const section=element(
        "section",null,parent,"synthesis"
    );

    element("small","SPECIALIST INTELLIGENCE",section);

    if(data.status==="unavailable"){

        element("p",data.reason,section);
        return;
    }

    if(data.project_id!==project||
       data.deployment_authorized!==false){

        throw Error("Specialist identity mismatch");
    }

    if(data.status==="insufficient-evidence"){

        element(
            "p",
            "Insufficient indexed source for specialist analysis.",
            section
        );

        return;
    }

    element(
        "h3",
        data.completed_count+" of "+
        data.planned_count+
        " specialist investigations completed",
        section
    );

    for(const item of data.specialists){

        const card=element(
            "details",null,section,"security-finding"
        );

        const name=item.specialist.charAt(0).toUpperCase()
            +item.specialist.slice(1);

        element(
            "summary",
            name+" · "+item.status.replaceAll("-"," "),
            card
        );

        if(item.analysis){

            renderAnswer(card,item.analysis);

        }else{

            element(
                "p",
                "No verified specialist answer available.",
                card
            );
        }
    }

    if(data.limitations?.length){

        evidence(
            section,
            "Specialist assessment limitations",
            data.limitations.join("\n")
        );
    }
}


function renderCentral(parent,data){

    if(
        !data||
        !["completed","limited"].includes(data.status)
    ){
        return false;
    }

    if(
        data.project_id!==project||
        data.deployment_authorized!==false||
        data.authoritative!==false
    ){
        throw Error("Central intelligence identity mismatch");
    }

    element("h3","Engineering assessment",parent);

    formattedAnswer(
        parent,
        data.answer.executive_summary
    );

    for(const section of data.answer.sections){

        element("h3",section.title,parent);

        for(const finding of section.findings){

            formattedAnswer(
                parent,
                finding.statement
            );

            const details=element(
                "details",null,parent
            );

            element(
                "summary",
                "Source evidence · "+
                finding.citations.join(" · "),
                details
            );

            for(const ref of finding.citations){

                const item=data.evidence[ref];

                if(!item)continue;

                evidence(
                    details,
                    ref+" · "+(item.path||item.type),
                    item.source||item
                );
            }
        }
    }

    const assurance=data.factual_assurance;

    if(assurance){

        const node=element(
            "details",null,parent
        );

        element(
            "summary",
            "Evidence assurance and limitations",
            node
        );

        element(
            "p",
            assurance.accepted_findings+
            " advisory findings retained. "+
            assurance.rejected_findings+
            " findings withheld by factual checks.",
            node
        );

        element(
            "p",
            "Citation identities have been checked. "+
            "Human factual review remains required.",
            node
        );

        for(const item of data.limitations||[]){

            element("p",item,node);
        }
    }

    return true;
}

function renderAssessment(report){

    if(
        report.deployment_authorized!==false||
        report.project_id!==project
    ){
        throw Error("Assessment identity mismatch");
    }

    const analysis=report.analysis;

    const workflow=report.workflow;

    const node=element(
        "article",null,$("messages"),"message"
    );

    element("small","CHRONOS / ENGINEERING ASSESSMENT",node);

    const stats=element("div",null,node,"assessment");

    for(const [name,value] of [

        ["ENGINEERING DECISION",workflow.status],

        ["SECURITY",workflow.security?.status||"Not assessed"],

        ["SOFTWARE VALIDATION",workflow.validation?.status||"Not executed"]

    ]){

        const item=element("div",null,stats);

        element("small",name,item);

        element("strong",value.replaceAll("-"," "),item);
    }

    if(workflow.security?.status==="passed"){

        element(
            "p",
            "Security scanner findings: "+
            workflow.security.findings+
            ". SBOM generated: "+
            (workflow.security.sbom_generated?"Yes":"No")+
            ". A passed scan is not a security certification.",
            node
        );
    }

    if(renderCentral(node,report.central_intelligence)){

        const original=element(
            "details",null,node
        );

        element(
            "summary",
            "Original source investigation",
            original
        );

        renderAnswer(original,analysis);

    }else{

        renderAnswer(node,analysis);

        if(report.central_intelligence?.status==="unavailable"){

            element(
                "p",
                "Central synthesis unavailable. "+
                "Showing original advisory analysis.",
                node
            );
        }
    }

    const specialists=element(
        "details",null,node
    );

    element(
        "summary",
        "Detailed specialist evidence",
        specialists
    );

    renderSpecialists(
        specialists,
        report.specialist_assessment
    );

    renderSynthesis(node,report.synthesis);

    if(workflow.blocking_reasons?.length){

        evidence(
            node,
            "Engineering blockers",
            workflow.blocking_reasons.join("\n")
        );
    }

    evidence(node,"Engineering workflow",workflow.stages);

    evidence(
        node,
        "Assessment boundaries",
        "Performance qualification: not assessed.\n"+
        "Automated remediation: not assessed.\n"+
        "Project code execution: not authorized.\n"+
        "Release and deployment: not authorized."
    );

    hasSource=(
        analysis.generated_by!=="deterministic-evidence-summary"
        &&analysis.answer?.status==="answered"
    );

    $("followup").hidden=!hasSource;
}

async function poll(identifier){

    const deadline=Date.now()+60*60*1000;

    while(Date.now()<deadline){

        const job=await api(
            "/api/v3/investigations/"+identifier
        );

        if(
            job.job_id!==identifier||
            job.deployment_authorized!==false
        ){
            throw Error("Invalid investigation identity");
        }

        stages(job.progress||[]);

        if(job.project_id)project=job.project_id;

        if(job.status==="completed"){

            $("activity").hidden=true;

            renderAssessment(job.result);

            return;
        }

        if(job.status==="failed"){

            throw Error(
                job.message||"Investigation failed"
            );
        }

        if(!["queued","running"].includes(job.status)){
            throw Error("Unexpected investigation status");
        }

        await new Promise(resolve=>setTimeout(resolve,1500));
    }

    throw Error("Polling limit reached. Reload to check the investigation.");
}


// BROWSER_TRANSCRIPT_RECOVERY_V1

function savedSession(){

    return JSON.parse(
        sessionStorage.getItem(SESSION)||"null"
    );
}

function updateSession(changes){

    const saved=savedSession();

    if(!saved)throw Error("Conversation session unavailable");

    sessionStorage.setItem(
        SESSION,
        JSON.stringify({...saved,...changes})
    );
}

function verifyTurn(state,identifier,parent,projectId){

    if(
        state.job_id!==identifier||
        state.project_id!==projectId||
        state.parent_id!==parent||
        state.deployment_authorized!==false
    ){
        throw Error("Conversation identity mismatch");
    }
}

function renderCompletedTurn(state,parent,root,source){

    const result=state.result;

    if(
        state.status!=="completed"||
        result?.parent_investigation_id!==parent||
        result?.root_investigation_id!==root||
        result?.project_id!==project||
        result?.authoritative!==false||
        result?.deployment_authorized!==false||
        result?.analysis?.freshness?.source_fingerprint!==source||
        result?.analysis?.freshness?.post_investigation_verified!==true
    ){
        throw Error("Unverified conversation evidence");
    }

    const node=element(
        "article",null,$("messages"),"message"
    );

    element("small","CHRONOS",node);

    element(
        "small",
        "ADVISORY SOURCE ANALYSIS",
        node
    );

    renderAnswer(node,result.analysis);

    activeJob=state.job_id;
    previousQuestion=state.question;
}

async function recover(identifier,repository,question){

    setBusy(true);

    showConversation(repository);

    $("messages").replaceChildren();

    message("You",question);

    $("activity").hidden=false;

    try{

        await poll(identifier);

        activeJob=identifier;

        const root=await api(
            "/api/v3/investigations/"+identifier
        );

        if(
            root.status!=="completed"||
            root.job_id!==identifier||
            root.deployment_authorized!==false||
            root.result?.project_id!==project
        ){
            throw Error("Invalid root investigation");
        }

        const source=root.result.source_fingerprint;

        const saved=savedSession();

        const turns=saved?.turns||[];

        if(
            !Array.isArray(turns)||
            turns.length>23||
            new Set(turns).size!==turns.length
        ){
            throw Error("Invalid stored conversation history");
        }

        for(const id of turns){

            if(!/^[a-f0-9]{32}$/.test(id)){
                throw Error("Invalid stored turn identity");
            }

            const state=await api(
                "/api/v3/investigations/"+id
            );

            verifyTurn(state,id,activeJob,project);

            message("You",state.question);

            renderCompletedTurn(
                state,activeJob,identifier,source
            );
        }

        const pending=saved?.pending;

        if(pending){

            if(
                !/^[a-f0-9]{32}$/.test(pending.id)||
                pending.parent!==activeJob||
                turns.includes(pending.id)
            ){
                throw Error("Invalid pending conversation");
            }

            message("You",pending.question);

            await completePendingTurn(
                pending.id,
                pending.parent,
                identifier,
                source
            );
        }

    }catch(reason){

        error(reason.message);

    }finally{

        $("activity").hidden=true;
        setBusy(false);
    }
}

async function completePendingTurn(id,parent,root,source){

    const deadline=Date.now()+30*60*1000;

    $("activity").hidden=false;

    $("activity-title").textContent=
        "Retrieving conversation evidence";

    while(Date.now()<deadline){

        const state=await api(
            "/api/v3/investigations/"+id
        );

        verifyTurn(state,id,parent,project);

        stages(state.progress||[]);

        if(state.status==="completed"){

            renderCompletedTurn(
                state,parent,root,source
            );

            const session=savedSession();

            const turns=session.turns||[];

            updateSession({
                turns:[...turns,id],
                pending:null
            });

            return;
        }

        if(
            ["failed","interrupted"].includes(state.status)
        ){

            updateSession({pending:null});

            throw Error(
                state.message||"Follow-up did not complete"
            );
        }

        if(!["queued","running"].includes(state.status)){
            throw Error("Invalid conversation state");
        }

        await new Promise(
            resolve=>setTimeout(resolve,1000)
        );
    }

    throw Error(
        "Conversation still pending. Reload to recover."
    );
}

$("investigation-form").onsubmit=async event=>{

    event.preventDefault();

    if(busy)return;

    error("");

    const repository=
        $("repository").value.trim()||
        $("projects").value;

    const question=
        $("question").value.trim()||
        DEFAULT_QUESTION;

    if(!repository){

        error("Enter a GitHub repository URL or select a project.");

        return;
    }

    setBusy(true);

    try{

        const job=await api(
            "/api/v3/investigations",
            {repository,question}
        );

        if(
            !/^[a-f0-9]{32}$/.test(job.job_id)||
            job.deployment_authorized!==false
        ){
            throw Error("Invalid investigation response");
        }

        activeJob=job.job_id;

        previousQuestion=question;

        sessionStorage.setItem(
            SESSION,
            JSON.stringify({
                identifier:activeJob,
                repository,
                question
            })
        );

        await recover(
            activeJob,repository,question
        );

    }catch(reason){

        error(reason.message);

    }finally{

        setBusy(false);
    }
};


// LINKED_CONVERSATION_THREADS_V1

$("followup").onsubmit=async event=>{

    event.preventDefault();

    if(busy||!project||!activeJob)return;

    const question=$("followup-question").value.trim();

    if(!question)return;

    const parent=activeJob;

    setBusy(true);
    error("");

    try{

        const session=savedSession();

        if(!session){
            throw Error("Conversation session unavailable");
        }

        if(session.pending){
            throw Error(
                "A previous turn is pending. Reload to recover."
            );
        }

        if((session.turns||[]).length>=23){
            throw Error(
                "Conversation limit reached. Start a new investigation."
            );
        }

        const root=await api(
            "/api/v3/investigations/"+session.identifier
        );

        if(
            root.status!=="completed"||
            root.deployment_authorized!==false||
            root.result?.project_id!==project
        ){
            throw Error("Root investigation unavailable");
        }

        const job=await api("/api/v3/followups",{
            parent_id:parent,
            question
        });

        verifyTurn(job,job.job_id,parent,project);

        if(!/^[a-f0-9]{32}$/.test(job.job_id)){
            throw Error("Invalid follow-up identity");
        }

        updateSession({
            pending:{
                id:job.job_id,
                parent,
                question
            }
        });

        message("You",question);

        $("followup-question").value="";

        await completePendingTurn(
            job.job_id,
            parent,
            session.identifier,
            root.result.source_fingerprint
        );

    }catch(reason){

        error(reason.message);

    }finally{

        $("activity").hidden=true;
        setBusy(false);
    }
};

$("reset").onclick=()=>{

    if(busy)return;

    sessionStorage.removeItem(SESSION);

    location.reload();
};

document.querySelectorAll(
    "[data-question]"
).forEach(button=>{

    button.onclick=()=>{

        $("question").value=button.dataset.question;

        $("repository").focus();
    };
});

$("projects").onchange=()=>{

    if($("projects").value){
        $("repository").value="";
    }
};

async function initialize(){

    try{

        const workspace=await api("/api/v2/workspace");

        for(const item of workspace.projects||[]){

            if(!/^[a-f0-9]{16}$/.test(item.id))continue;

            const option=element(
                "option",item.name,$("projects")
            );

            option.value=item.id;
        }

        $("connection").textContent="LOCAL ENGINE CONNECTED";

        $("connection").style.color="#9cc4ae";

        const saved=JSON.parse(
            sessionStorage.getItem(SESSION)||"null"
        );

        if(saved&&/^[a-f0-9]{32}$/.test(saved.identifier)){

            activeJob=saved.identifier;
            previousQuestion=saved.question;

            await recover(
                saved.identifier,
                saved.repository,
                saved.question
            );
        }

    }catch(reason){

        error(reason.message);

        $("connection").textContent="CONNECTION UNAVAILABLE";
    }
}

initialize();
