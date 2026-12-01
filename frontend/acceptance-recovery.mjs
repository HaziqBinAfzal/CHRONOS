import { chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";

const BASE="http://127.0.0.1:8791";

const PROJECT="98dcc8bfc8c7c70d";

const STORAGE="chronos.intelligence.v3";

const OUTPUT=path.resolve(
  "../storage/verification/ai-recovery"
);

const report={
  started_at:new Date().toISOString(),
  project_id:PROJECT,
  checks:[],
  deployment_authorized:false,
  status:"running"
};

function pass(name,details={}){
  report.checks.push({
    name,
    status:"passed",
    ...details
  });

  console.log("[PASS]",name);
}

const browser=await chromium.launch({
  headless:true
});

const context=await browser.newContext({
  viewport:{width:1440,height:1000}
});

const page=await context.newPage();

const errors=[];
let submissions=0;

page.on("pageerror",error=>{
  errors.push(error.message);
});

page.on("request",request=>{
  if(
    request.method()==="POST" &&
    new URL(request.url()).pathname==="/api/v2/jobs"
  ){
    submissions++;
  }
});

async function openIntelligence(){

  await page.goto(
    BASE+"/chronos-v3/index.html",
    {waitUntil:"domcontentloaded"}
  );

  await page.locator("#launch").click();

  await page.locator("#workspace").waitFor({
    state:"visible"
  });

  const selector=page.locator(
    "#workspace aside select"
  ).first();

  await selector.locator(
    `option[value="${PROJECT}"]`
  ).waitFor({state:"attached"});

  await selector.selectOption(PROJECT);

  await page.locator(
    '#navigation [data-view="Intelligence"]'
  ).click();

  await page.locator(".ai-studio").waitFor();
}

async function records(){

  return page.evaluate(
    ({storage,project})=>{

      const data=JSON.parse(
        localStorage.getItem(storage)||"{}"
      );

      return data[project]||[];

    },
    {storage:STORAGE,project:PROJECT}
  );
}

try{

  await openIntelligence();

  pass("Intelligence workspace opened");

  await page.getByRole("button",{
    name:"New conversation",
    exact:true
  }).click();

  const question=
    "Explain how the reference application release adapter "+
    "verifies the runtime, builds the application and "+
    "prevents unauthorized deployment. Cite actual source code.";

  await page.locator(
    ".ai-composer textarea"
  ).fill(question);

  await page.locator(
    ".ai-composer button"
  ).click();

  await page.waitForFunction(
    ({storage,project})=>{

      const data=JSON.parse(
        localStorage.getItem(storage)||"{}"
      );

      return (data[project]||[]).some(
        session=>session.messages.some(
          message=>/^[a-f0-9]{32}$/.test(
            message.job_id||""
          )
        )
      );

    },
    {storage:STORAGE,project:PROJECT},
    {timeout:30000}
  );

  const before=(await records()).find(
    session=>session.messages.some(
      message=>message.question===question
    )
  );

  assert(before);

  const original=before.messages.find(
    message=>message.question===question
  );

  assert(original);

  const jobId=original.job_id;

  assert.match(jobId,/^[a-f0-9]{32}$/);

  assert.equal(submissions,1);

  report.job_id=jobId;
  report.session_id=before.id;

  pass("Real server job created",{
    job_id:jobId
  });

  const stateBefore=await page.evaluate(
    async id=>{
      const response=await fetch("/api/v2/jobs/"+id);
      if(!response.ok)throw Error("Job unavailable");
      return response.json();
    },
    jobId
  );

  assert.equal(stateBefore.project_id,PROJECT);
  assert.equal(stateBefore.action,"ask");

  report.status_before_reload=stateBefore.status;

  assert(
    ["queued","running"].includes(stateBefore.status),
    "Investigation completed too quickly to prove active recovery"
  );

  console.log(
    "[INFO] Status before reload:",
    stateBefore.status
  );

  await openIntelligence();

  pass("Browser reloaded during active investigation");

  await page.waitForFunction(
    ({storage,project,id})=>{

      const data=JSON.parse(
        localStorage.getItem(storage)||"{}"
      );

      return (data[project]||[]).some(
        session=>session.messages.some(
          message=>
            message.job_id===id &&
            ["completed","error"].includes(message.status)
        )
      );

    },
    {
      storage:STORAGE,
      project:PROJECT,
      id:jobId
    },
    {timeout:300000}
  );

  const recovered=(await records()).find(
    session=>session.id===before.id
  );

  assert(recovered);

  const message=recovered.messages.find(
    item=>item.job_id===jobId
  );

  assert(message);

  assert.equal(
    message.status,
    "completed",
    message.answer
  );

  assert.equal(submissions,1);

  pass("Original investigation recovered without duplicate submission");

  assert.equal(message.authoritative,false);

  assert(
    typeof message.answer==="string" &&
    message.answer.trim().length>30
  );

  pass("Actual advisory answer received");

  assert(
    Array.isArray(message.citations) &&
    message.citations.length>0
  );

  pass("Source citations preserved",{
    count:message.citations.length
  });

  assert(
    Array.isArray(message.evidence) &&
    message.evidence.length>0
  );

  const excerpts=message.evidence.filter(
    item=>
      typeof item.source==="string" &&
      item.source.trim().length>0
  );

  assert(excerpts.length>0);

  pass("Actual source code excerpts preserved",{
    count:excerpts.length
  });

  await page.locator(
    ".ai-message"
  ).filter({hasText:question}).waitFor();

  const item=page.locator(
    ".ai-message"
  ).filter({hasText:question}).last();

  await item.locator(
    ".ai-evidence > summary"
  ).click();

  const source=item.locator(
    ".ai-evidence details"
  ).first();

  await source.locator("summary").click();

  assert(
    (await source.locator("pre").textContent())
      .includes("source")
  );

  pass("Source evidence rendered in browser");

  const backend=await page.evaluate(
    async id=>{
      const response=await fetch("/api/v2/jobs/"+id);
      if(!response.ok)throw Error("Job unavailable");
      return response.json();
    },
    jobId
  );

  assert.equal(backend.status,"completed");
  assert.equal(backend.project_id,PROJECT);
  assert.equal(backend.deployment_authorized,false);

  assert.equal(
    backend.result.data.freshness
      .post_investigation_verified,
    true
  );

  pass("Backend source freshness verified");

  assert.equal(errors.length,0);

  pass("No browser JavaScript errors");

  report.answer=message.answer;
  report.citations=message.citations;
  report.evidence_count=message.evidence.length;
  report.submissions=submissions;

  await fs.writeFile(
    path.join(OUTPUT,"completed-job.json"),
    JSON.stringify(backend,null,2)
  );

  report.status="passed";

}catch(error){

  report.status="failed";
  report.error=error.message;

  console.error("[FAIL]",error.message);

  process.exitCode=1;

}finally{

  report.finished_at=new Date().toISOString();
  report.browser_errors=errors;

  await fs.writeFile(
    path.join(OUTPUT,"browser-recovery.json"),
    JSON.stringify(report,null,2)
  );

  console.log(JSON.stringify(report,null,2));

  await browser.close();
}
