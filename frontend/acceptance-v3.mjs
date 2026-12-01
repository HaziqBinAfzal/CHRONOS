import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";

let chromium;

try {
  ({chromium}=await import("playwright"));
} catch {
  ({chromium}=await import("@playwright/test"));
}

const ROOT="http://127.0.0.1:8791";
const URL=ROOT+"/chronos-v3/index.html";

const OUTPUT=path.resolve(
  "../storage/verification/v3"
);

await fs.mkdir(OUTPUT,{recursive:true});

const results=[];
const errors=[];
const failedRequests=[];
const apiOperations=[];

const browser=await chromium.launch({
  headless:true
});

const context=await browser.newContext({
  viewport:{width:1600,height:1000},
  deviceScaleFactor:1
});

const page=await context.newPage();

page.setDefaultTimeout(15000);

page.on("pageerror",error=>{
  errors.push(error.message);
});

page.on("console",message=>{
  if(message.type()==="error"){
    errors.push(message.text());
  }
});

page.on("requestfailed",request=>{
  const reason=request.failure()?.errorText;

  if(reason!=="net::ERR_ABORTED"){
    failedRequests.push({
      url:request.url(),
      reason
    });
  }
});

page.on("response",response=>{
  if(response.status()>=400){
    failedRequests.push({
      url:response.url(),
      status:response.status()
    });
  }
});

page.on("request",request=>{

  if(
    request.method()==="POST"&&
    request.url().includes("/api/v2/jobs")
  ){

    try{

      const payload=request.postDataJSON();

      apiOperations.push({
        action:payload.action,
        project_id:payload.project_id,
        approve_execution:
          payload.approve_execution??false
      });

    }catch{}
  }
});

async function test(name,operation){

  const started=Date.now();

  try{

    await operation();

    results.push({
      name,
      status:"PASS",
      duration_ms:Date.now()-started
    });

    console.log("[PASS]",name);

  }catch(error){

    results.push({
      name,
      status:"FAIL",
      error:error.message,
      duration_ms:Date.now()-started
    });

    console.log("[FAIL]",name,error.message);

    await Promise.resolve({
      path:path.join(
        OUTPUT,
        "failure-"+results.length+".png"
      )
    }).catch(()=>{});
  }
}

async function shot(name){

  await Promise.resolve({
    path:path.join(OUTPUT,name+".png"),
    fullPage:true
  });
}

async function openView(name){

  const button=page.locator(
    `#navigation [data-view="${name}"]`
  );

  await button.waitFor({state:"visible"});
  await button.click();

  await page.waitForTimeout(700);

  const content=page.locator("#content");

  await content.waitFor({state:"visible"});

  await page.waitForFunction(()=>{

    const element=document.querySelector("#content");

    return element&&element.innerText.trim().length>10;

  },null,{timeout:15000});
}

async function enterWorkspace(){

  if(!await page.locator("#workspace").isVisible()){

    await page.locator("#launch").click();
  }

  await page.locator("#workspace")
    .waitFor({state:"visible"});

  await page.waitForFunction(()=>{

    const select=document.querySelector(
      "#workspace aside select"
    );

    return select&&select.options.length>=2;

  },null,{timeout:15000});

  await page.waitForTimeout(1000);
}

async function switchProject(id){

  const selector=page.locator(
    "#workspace aside select"
  ).first();

  await selector.selectOption(id);

  await page.waitForTimeout(1500);

  assert.equal(await selector.inputValue(),id);
}

const CHRONOS="98dcc8bfc8c7c70d";
const STRATUM="ffe1918aba652502";

const views=[
  "Overview",
  "Intelligence",
  "Missions",
  "Repository",
  "Pipelines",
  "Performance",
  "Security",
  "Changes",
  "Releases",
  "Applications"
];

try{

await test("Landing page loads",async()=>{

  const response=await page.goto(URL);

  assert.equal(response.status(),200);

  await page.locator("#launch").waitFor();

  await shot("01-landing-desktop");
});

await test("Workspace entry",async()=>{

  await enterWorkspace();

  await shot("02-workspace-desktop");
});

await test("Ten navigation destinations available",async()=>{

  for(const view of views){

    assert.equal(

      await page.locator(
        `#navigation [data-view="${view}"]`
      ).count(),

      1,
      "Missing workspace: "+view
    );
  }
});

await test("Select CHRONOS repository",async()=>{

  await switchProject(CHRONOS);
});

for(const [index,view] of views.entries()){

  await test("Render "+view,async()=>{

    await openView(view);

    await shot(
      "workspace-"+String(index+1).padStart(2,"0")+
      "-"+view.toLowerCase()
    );
  });
}

await test("Command palette keyboard navigation",async()=>{

  await page.keyboard.press("Control+k");

  const dialog=page.locator("dialog.chronos-palette");

  await dialog.waitFor({state:"visible"});

  await dialog.locator("input").fill("Security");

  await shot("03-command-palette");

  await dialog.locator("input").press("Enter");

  await dialog.waitFor({state:"hidden"});

  assert.equal(

    await page.locator(
      '#navigation [data-view="Security"].active'
    ).count(),

    1
  );
});

await test("Focus mode and restoration",async()=>{

  const focus=page.locator("#focus-mode");

  await focus.click();

  assert.equal(

    await page.locator("#workspace>aside").isVisible(),

    false
  );

  await focus.click();

  assert.equal(

    await page.locator("#workspace>aside").isVisible(),

    true
  );
});

await test("Live AI investigation",async()=>{

  await openView("Intelligence");

  const studio=page.locator(".ai-studio");

  await studio.getByRole("button",{
    name:"New conversation",
    exact:true
  }).click();

  const question=
    "How does CHRONOS prevent AI investigations from "+
    "authorizing deployments? Cite the actual source code.";

  await studio.locator("textarea").fill(question);

  const submitted=page.waitForResponse(response=>

    response.url().endsWith("/api/v2/jobs")&&
    response.request().method()==="POST",

    {timeout:30000}
  );

  await studio.locator(
    ".ai-composer button"
  ).click();

  const response=await submitted;

  assert.equal(response.status(),202);

  await page.waitForFunction(()=>{

    const message=document.querySelector(
      ".ai-message:last-child"
    );

    return message&&
      message.innerText.includes("CHRONOS / completed");

  },null,{timeout:300000});

  const answer=await studio.locator(
    ".ai-answer"
  ).last().innerText();

  assert.ok(answer.trim().length>20);

  await fs.writeFile(

    path.join(OUTPUT,"ai-answer.txt"),

    answer
  );

  await shot("04-real-ai-answer");
});

await test("AI source citations visible",async()=>{

  const drawer=page.locator(".ai-evidence").last();

  await drawer.waitFor();

  await drawer.locator("summary").first().click();

  assert.ok((await drawer.innerText()).length>30);

  await shot("05-ai-citations");
});

await test("Contextual follow-up",async()=>{

  const studio=page.locator(".ai-studio");

  await studio.locator("textarea").fill(
    "Which backend boundary enforces that restriction?"
  );

  const submitted=page.waitForRequest(request=>

    request.method()==="POST"&&
    request.url().endsWith("/api/v2/jobs"),

    {timeout:30000}
  );

  await studio.locator(".ai-composer button").click();

  const request=await submitted;

  const payload=request.postDataJSON();

  assert.equal(payload.project_id,CHRONOS);

  assert.ok(
    payload.question.includes("Previous question:")
  );

  assert.ok(
    payload.question.includes("Follow-up:")
  );

  await page.waitForFunction(()=>{

    const message=document.querySelector(
      ".ai-message:last-child"
    );

    return message&&
      message.innerText.includes("CHRONOS / completed");

  },null,{timeout:300000});

  assert.equal(
    await studio.locator(".ai-message").count(),
    2
  );

  await shot("06-contextual-conversation");
});

await test("Conversation persists after reload",async()=>{

  await page.reload();

  await enterWorkspace();

  await switchProject(CHRONOS);

  await openView("Intelligence");

  const messages=page.locator(".ai-message");

  await messages.first().waitFor();

  assert.ok(await messages.count()>=2);

  assert.ok(

    (await page.locator(".ai-feed").innerText())

    .includes("Which backend boundary enforces")
  );
});

await test("Repository conversation isolation",async()=>{

  await switchProject(STRATUM);

  await openView("Intelligence");

  const text=await page.locator(
    ".ai-feed"
  ).innerText();

  assert.ok(
    !text.includes("Which backend boundary enforces")
  );

  await switchProject(CHRONOS);

  await openView("Intelligence");

  assert.ok(

    (await page.locator(".ai-feed").innerText())

    .includes("Which backend boundary enforces")
  );
});

await test("STRATUM remediation evidence",async()=>{

  await switchProject(STRATUM);

  await openView("Changes");

  await page.waitForFunction(()=>{

    return document.querySelector("#content")
      ?.innerText.includes("pytest");

  },null,{timeout:20000});

  await shot("07-stratum-remediation");
});

await test("CHRONOS release integrity evidence",async()=>{

  await switchProject(CHRONOS);

  await openView("Releases");

  await page.getByText(
    "Measured fingerprints",
    {exact:true}
  ).waitFor();

  const content=await page.locator(
    ".release-studio"
  ).innerText();

  assert.ok(content.includes("fingerprint-matched"));

  assert.ok(content.includes("Unauthorized"));

  await shot("08-release-integrity");
});

await test("Actual custom AI mission",async()=>{

  await openView("Missions");

  const control=page.locator(".mission-control");

  await control.locator("select").selectOption("custom");

  await control.locator("textarea").fill(

    "Explain the purpose of the repository indexing engine. "+
    "Cite current source evidence."

  );

  const response=page.waitForResponse(response=>

    response.url().endsWith("/api/v2/jobs")&&
    response.request().method()==="POST",

    {timeout:30000}
  );

  await control.getByRole("button",{
    name:"Execute mission",
    exact:true
  }).click();

  assert.equal((await response).status(),202);

  await page.waitForFunction(()=>{

    return [...document.querySelectorAll(
      ".mission-history summary"
    )].some(element=>

      element.textContent.includes(
        "Custom investigation / completed"
      )
    );

  },null,{timeout:300000});

  await page.locator(
    ".mission-history details"
  ).first().locator("summary").first().click();

  await shot("09-completed-mission");
});

await test("No software execution approved",async()=>{

  assert.ok(apiOperations.length>=3);

  assert.ok(apiOperations.every(operation=>

    operation.action==="ask"&&
    operation.approve_execution===false

  ));
});

for(const [label,width,height] of [

  ["tablet",1024,900],
  ["mobile",390,844]

]){

  await page.setViewportSize({width,height});

  for(const view of views){

    await test(
      label+" layout: "+view,
      async()=>{

        await openView(view);

        const dimensions=await page.evaluate(()=>({

          viewport:window.innerWidth,

          document:
            document.documentElement.scrollWidth

        }));

        await shot(
          label+"-"+view.toLowerCase()
        );

        assert.ok(

          dimensions.document<=dimensions.viewport+2,

          "Horizontal overflow: "+
          JSON.stringify(dimensions)
        );
      }
    );
  }
}

await test("No browser runtime errors",async()=>{

  assert.equal(

    errors.length,0,

    JSON.stringify(errors)
  );
});

await test("No unexpected failed requests",async()=>{

  assert.equal(

    failedRequests.length,0,

    JSON.stringify(failedRequests)
  );
});

}finally{

  const report={

    generated_at:new Date().toISOString(),

    total:results.length,

    passed:results.filter(r=>
      r.status==="PASS"
    ).length,

    failed:results.filter(r=>
      r.status==="FAIL"
    ).length,

    tests:results,

    browser_errors:errors,

    failed_requests:failedRequests,

    api_operations:apiOperations
  };

  await fs.writeFile(

    path.join(OUTPUT,"acceptance-report.json"),

    JSON.stringify(report,null,2)
  );

  console.log("\n=== CHRONOS V3 ACCEPTANCE SUMMARY ===");

  console.log("Total:",report.total);
  console.log("Passed:",report.passed);
  console.log("Failed:",report.failed);

  console.log("\n=== FAILED TESTS ===");

  for(const failure of results.filter(
    result=>result.status==="FAIL"
  )){

    console.log(failure.name,":",failure.error);
  }

  console.log("\nBrowser errors:",errors.length);

  console.log(
    "Failed requests:",failedRequests.length
  );

  console.log("Evidence directory:",OUTPUT);

  await browser.close();

  if(report.failed>0)process.exitCode=1;
}
