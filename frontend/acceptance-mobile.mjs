import {chromium} from "playwright";

const browser=await chromium.launch({
 headless:true
});

const page=await browser.newPage({
 viewport:{width:390,height:844}
});

const views=[
 "Overview","Intelligence","Missions",
 "Repository","Pipelines","Performance",
 "Security","Changes","Releases","Applications"
];

let passed=0;
let failed=0;

try{

 await page.goto(
   "http://127.0.0.1:8791/chronos-v3/index.html"
 );

 await page.locator("#launch").click();

 await page.waitForFunction(()=>{

   const select=document.querySelector(
     "#workspace aside select"
   );

   return select&&select.options.length>=2;
 });

 await page.waitForTimeout(1500);

 for(const view of views){

   await page.locator(
     `#navigation [data-view="${view}"]`
   ).click();

   await page.waitForTimeout(1000);

   const result=await page.evaluate(()=>{

     const width=window.innerWidth;

     const offenders=[
       ...document.querySelectorAll("body *")
     ].filter(element=>{

       const rect=element.getBoundingClientRect();

       if(!rect.width||!rect.height)return false;

       let parent=element.parentElement;

       while(parent){

         const style=getComputedStyle(parent);

         if(
           ["auto","scroll","hidden","clip"]
           .includes(style.overflowX)
         )return false;

         parent=parent.parentElement;
       }

       return rect.right>width+2;

     }).map(element=>({

       tag:element.tagName,
       id:element.id,
       class:element.getAttribute("class"),
       width:Math.round(
         element.getBoundingClientRect().width
       )

     })).slice(0,10);

     return {
       viewport:width,
       document:document.documentElement.scrollWidth,
       offenders
     };
   });

   if(result.document<=result.viewport+2){

     passed++;
     console.log("[PASS]",view,result.document+"px");

   }else{

     failed++;

     console.log(
       "[FAIL]",view,JSON.stringify(result)
     );
   }
 }

 console.log("\n=== MOBILE ACCEPTANCE ===");
 console.log("Passed:",passed);
 console.log("Failed:",failed);

}finally{

 await browser.close();
}

if(failed)process.exitCode=1;
