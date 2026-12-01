"use strict";

window.renderRepository = async function(
 area, project, investigate
){

 const panel=document.createElement("section");
 panel.className="repository-studio";
 area.append(panel);

 function E(tag,value,parent,cls){
   const e=document.createElement(tag);
   if(value!==null)e.textContent=String(value);
   if(cls)e.className=cls;
   parent.append(e);
   return e;
 }

 const status=E(
   "small","Loading indexed source export...",panel
 );

 let report;

 try{

   const response=await fetch(
     "./repositories/"+encodeURIComponent(project)+".json",
     {
       cache:"no-store",
       signal:AbortSignal.timeout(20000)
     }
   );

   if(!response.ok){
     throw Error("Source export unavailable");
   }

   report=await response.json();

   if(
     report.schema_version!==1||
     report.project_id!==project||
     report.read_only!==true||
     !Array.isArray(report.files)
   ){
     throw Error("Repository context mismatch");
   }

 }catch(error){

   status.textContent=error.message;
   return;
 }

 if(!panel.isConnected)return;

 status.textContent=
   "READ-ONLY SOURCE EXPORT / "+
   new Date(report.exported_at).toLocaleString();

 const heading=E("div",null,panel,"repo-heading");

 E("h2",report.name,heading);

 E("small",
   "INDEX / "+report.index_fingerprint.slice(0,12),
   heading
 );

 const metadata=E("div",null,panel,"repo-metadata");

 E("span","Branch: "+(report.git.branch||"Unavailable"),metadata);
 E("span","HEAD: "+(report.git.head?.slice(0,12)||"No commit"),metadata);
 E("span",
   report.git.dirty===null?"Git status unavailable":
   report.git.dirty?"Uncommitted changes":"Clean working tree",
   metadata
 );
 E("span",report.file_count+" source files",metadata);
 E("span",report.excluded_count+" excluded",metadata);

 E("p",
   "Historical export. Modified, restricted and unsupported "+
   "files may be excluded. Refresh the export after source changes.",
   panel
 );

 const layout=E("div",null,panel,"repo-layout");

 const sidebar=E("section",null,layout,"repo-files");
 const editor=E("section",null,layout,"repo-editor");
 const inspector=E("section",null,layout,"repo-inspector");

 E("small","SOURCE EXPLORER",sidebar);

 const filter=E("input",null,sidebar);

 filter.placeholder="Find file...";
 filter.setAttribute("aria-label","Find source file");

 const files=E("div",null,sidebar,"repo-tree");

 let selected=null;
 let fileButtons=[];

 function drawFiles(){

   files.replaceChildren();
   fileButtons=[];

   const query=filter.value.toLowerCase();

   const matching=report.files.filter(
     file=>file.path.toLowerCase().includes(query)
   );

   E("small",matching.length+" files",files);

   for(const file of matching){

     const button=E("button",file.path,files);

     fileButtons.push([button,file.path]);

     button.classList.toggle(
       "active",selected?.path===file.path
     );

     button.onclick=()=>select(file);
   }

   if(!matching.length){
     E("p","No matching source files.",files);
   }
 }

 filter.oninput=drawFiles;

 function highlight(line,parent){

   const tokens=line.split(
     /(\b(?:def|class|import|from|return|if|else|for|while|try|except|const|let|function|async|await|export|new|raise|with|None|True|False)\b|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|#[^\n]*)/g
   );

   for(const token of tokens){

     const span=E("span",token,parent);

     if(/^[#"']/.test(token)){
       span.className="source-literal";
     }else if(
       /^(def|class|import|from|return|if|else|for|while|try|except|const|let|function|async|await|export|new|raise|with|None|True|False)$/.test(token)
     ){
       span.className="source-keyword";
     }
   }
 }

 function dependencies(file){

   inspector.replaceChildren();

   E("small","DEPENDENCY INSPECTOR",inspector);

   E("h3","Connected modules",inspector);

   const related=report.dependencies.filter(
     edge=>edge.source===file.path||
           edge.target===file.path
   );

   const svg=document.createElementNS(
     "http://www.w3.org/2000/svg","svg"
   );

   svg.setAttribute("viewBox","0 0 280 280");
   svg.setAttribute(
     "aria-label","Detected Python module relationships"
   );

   inspector.append(svg);

   function S(tag,attributes){

     const e=document.createElementNS(
       "http://www.w3.org/2000/svg",tag
     );

     for(const [k,v] of Object.entries(attributes)){
       e.setAttribute(k,v);
     }

     svg.append(e);
     return e;
   }

   S("circle",{
     cx:140,cy:140,r:92,
     stroke:"#53665e",
     fill:"none",
     "stroke-dasharray":"3 5"
   });

   S("circle",{
     cx:140,cy:140,r:36,
     fill:"#263932",
     stroke:"#92a99c"
   });

   const label=S("text",{
     x:140,y:144,fill:"#c8d9cf",
     "text-anchor":"middle","font-size":10
   });

   label.textContent="SOURCE";

   const paths=[...new Set(
     related.map(edge=>
       edge.source===file.path?
       edge.target:edge.source
     )
   )];

   const visible=paths.slice(0,10);

   visible.forEach((path,i)=>{

     const angle=i*Math.PI*2/visible.length-Math.PI/2;

     const x=140+92*Math.cos(angle);
     const y=140+92*Math.sin(angle);

     S("line",{
       x1:140,y1:140,x2:x,y2:y,
       stroke:"#637d70",
       "stroke-dasharray":"2 4"
     });

     const node=S("circle",{
       cx:x,cy:y,r:15,
       fill:"#1b2824",
       stroke:"#a2b8ab",
       tabindex:0,
       role:"button",
       "aria-label":path
     });

     const open=()=>{

       const target=report.files.find(
         item=>item.path===path
       );

       if(target)select(target);
     };

     node.addEventListener("click",open);

     node.addEventListener("keydown",event=>{
       if(event.key==="Enter"||event.key===" "){
         event.preventDefault();open();
       }
     });

     const text=S("text",{
       x,y:y+4,fill:"#b5c9bf",
       "text-anchor":"middle",
       "font-size":9,
       "pointer-events":"none"
     });

     text.textContent=i+1;
   });

   E("p",
     paths.length+" detected related source files",
     inspector
   );

   for(const path of paths){

     const button=E("button",path,inspector,"dep-link");

     button.onclick=()=>{
       const target=report.files.find(
         item=>item.path===path
       );

       if(target)select(target);
     };
   }

   if(!paths.length){
     E("p","No resolved absolute Python imports.",inspector);
   }

   E("small","RECENT GIT COMMITS",inspector);

   for(const commit of report.git.commits){

     const row=E("div",null,inspector,"commit-row");

     E("code",commit.commit,row);
     E("small",commit.date.slice(0,10),row);
   }

   if(!report.git.commits.length){
     E("p","No commit history available.",inspector);
   }
 }

 function select(file){

   selected=file;

   for(const [button,path] of fileButtons){
     button.classList.toggle("active",path===file.path);
   }

   editor.replaceChildren();

   const top=E("div",null,editor,"source-header");

   E("small",file.path,top);
   E("span",file.lines+" lines",top);

   const toolbar=E("div",null,editor,"source-tools");

   const search=E("input",null,toolbar);

   search.placeholder="Find in source";
   search.setAttribute("aria-label","Find in source");

   const analyze=E("button","Analyze with AI",toolbar);

   analyze.onclick=()=>{
     investigate(
       ("Analyze the responsibilities, important functions "+
       "and security boundaries of "+file.path+
       ". Cite source evidence.").slice(0,1000)
     );
   };

   const copy=E("button","Copy source",toolbar);

   copy.onclick=async()=>{

     try{
       await navigator.clipboard.writeText(file.source);
       copy.textContent="Copied";
     }catch{
       copy.textContent="Clipboard unavailable";
     }
   };

   const count=E("small","",editor);
   const source=E("div",null,editor,"source-code");

   function drawSource(){

     source.replaceChildren();

     const query=search.value.toLowerCase();

     let matches=0;

     file.source.split("\n").forEach((line,i)=>{

       const row=E("div",null,source,"code-line");

       E("span",i+1,row,"line-number");

       const code=E("code",null,row);

       highlight(line,code);

       if(query&&line.toLowerCase().includes(query)){
         row.classList.add("source-match");
         matches++;
       }
     });

     count.textContent=query?
       matches+" matching lines":"Read-only source";
   }

   search.oninput=drawSource;

   drawSource();
   dependencies(file);
 }

 drawFiles();

 if(report.files.length){

   select(
     report.files.find(file=>file.path.endsWith(".py"))||
     report.files[0]
   );

 }else{
   E("p","No permitted indexed files available.",editor);
 }

};
