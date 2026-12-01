import { chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";

const BASE="http://127.0.0.1:8791";

const SESSION="chronos.intelligence.session.v1";

const output=path.resolve(
    "../storage/verification/browser-final"
);

const stored=JSON.parse(
    await fs.readFile(
        "../storage/verification/linked-conversation/acceptance.json",
        "utf8"
    )
);

const turns=stored.map(item=>item.record.job_id);

const root=stored[0].record.result.root_investigation_id;

const report={
    started_at:new Date().toISOString(),
    checks:[],
    errors:[],
    deployment_authorized:false,
    status:"running"
};

function pass(name,details={}){

    report.checks.push({
        name,status:"passed",...details
    });

    console.log("[PASS]",name);
}

const browser=await chromium.launch({
    headless:true
});

try{

    const context=await browser.newContext({
        viewport:{width:1440,height:1000}
    });

    const page=await context.newPage();

    let submissions=0;

    page.on("pageerror",error=>{
        report.errors.push(error.message);
    });

    page.on("request",request=>{

        if(
            request.method()==="POST"&&
            new URL(request.url()).pathname.startsWith(
                "/api/v3/"
            )
        ){
            submissions++;
        }
    });

    const response=await context.request.get(
        BASE+"/api/v3/investigations/"+root
    );

    assert.equal(response.ok(),true);

    const original=await response.json();

    assert.equal(original.status,"completed");

    const initialQuestion=original.question||
        original.result.question||
        "Check repository";

    await page.goto(
        BASE+"/intelligence/index.html",
        {waitUntil:"domcontentloaded"}
    );

    await page.evaluate(
        ({key,root,question,turns})=>{

            sessionStorage.setItem(
                key,
                JSON.stringify({
                    identifier:root,
                    repository:"NOXIS",
                    question,
                    turns,
                    pending:null
                })
            );
        },
        {
            key:SESSION,
            root,
            question:initialQuestion,
            turns
        }
    );

    await page.reload({
        waitUntil:"domcontentloaded"
    });

    await page.waitForFunction(()=>{

        const messages=
            document.getElementById("messages");

        const reset=
            document.getElementById("reset");

        return messages&&
            messages.innerText.includes(
                "Explain S4 instead."
            )&&reset&&!reset.disabled;

    },null,{timeout:60000});

    const transcript=await page.locator(
        "#messages"
    ).innerText();

    for(const question of [
        "Explain security finding S3.",
        "How can I fix it?",
        "Has that fix been tested?",
        "Explain S4 instead."
    ]){

        assert.ok(transcript.includes(question));
    }

    pass("All four stored follow-up questions restored");

    assert.ok(
        transcript.includes(
            "No source-matched validated patch"
        )
    );

    pass("Original remediation evidence restored");

    assert.equal(submissions,0);

    pass("Reload did not resubmit investigations");

    const before=await page.locator(
        "#messages"
    ).innerText();

    await page.reload({
        waitUntil:"domcontentloaded"
    });

    await page.waitForFunction(()=>{

        const reset=
            document.getElementById("reset");

        return reset&&!reset.disabled&&
            document.getElementById("messages")
                ?.innerText.includes("Explain S4 instead.");

    },null,{timeout:60000});

    const after=await page.locator(
        "#messages"
    ).innerText();

    assert.equal(after,before);

    assert.equal(submissions,0);

    pass("Exact transcript reconstruction after repeated reload");

    await page.locator(
        "#followup-question"
    ).fill("How can I fix it?");

    await page.locator(
        "#followup"
    ).evaluate(form=>form.requestSubmit());

    await page.waitForFunction(
        ({key,count})=>{

            const saved=JSON.parse(
                sessionStorage.getItem(key)||"null"
            );

            return saved&&
                saved.turns?.length===count+1&&
                saved.pending===null;
        },
        {key:SESSION,count:turns.length},
        {timeout:60000}
    );

    const session=await page.evaluate(
        key=>JSON.parse(
            sessionStorage.getItem(key)
        ),
        SESSION
    );

    const latest=session.turns.at(-1);

    const latestResponse=await context.request.get(
        BASE+"/api/v3/investigations/"+latest
    );

    assert.equal(latestResponse.ok(),true);

    const latestRecord=await latestResponse.json();

    assert.equal(
        latestRecord.result.resolved_finding_reference,
        "S4"
    );

    assert.equal(
        latestRecord.result.parent_investigation_id,
        turns.at(-1)
    );

    assert.equal(
        latestRecord.deployment_authorized,
        false
    );

    assert.equal(submissions,1);

    pass("New follow-up retains restored S4 context");

    const finalText=await page.locator(
        "#messages"
    ).innerText();

    assert.ok(
        finalText.includes("Remediation evidence for S4")
    );

    pass("New remediation response displayed");

    await page.setViewportSize({
        width:390,
        height:844
    });

    const mobile=await page.evaluate(()=>({
        width:window.innerWidth,
        documentWidth:document.documentElement.scrollWidth
    }));

    assert.ok(
        mobile.documentWidth<=mobile.width+2,
        JSON.stringify(mobile)
    );

    pass("Mobile viewport without horizontal overflow",mobile);

    assert.equal(report.errors.length,0);

    pass("No browser JavaScript exceptions");

    report.status="passed";

}catch(error){

    report.status="failed";

    report.failure=error.message;

    console.error("[FAIL]",error.message);

    process.exitCode=1;

}finally{

    report.finished_at=new Date().toISOString();

    await fs.mkdir(output,{recursive:true});

    await fs.writeFile(
        path.join(output,"acceptance.json"),
        JSON.stringify(report,null,2)
    );

    await browser.close();

    console.log(JSON.stringify(report,null,2));
}
