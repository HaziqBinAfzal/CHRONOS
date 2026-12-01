"use strict";

document.addEventListener("DOMContentLoaded",()=>{

 const nav=document.getElementById("navigation");
 const launch=document.getElementById("launch");
 const workspace=document.getElementById("workspace");

 if(!nav||!launch||!workspace)return;

 const NS="http://www.w3.org/2000/svg";

 function E(tag,value,parent,cls){

   const node=document.createElement(tag);

   if(value!==null)node.textContent=value;
   if(cls)node.className=cls;

   parent.append(node);

   return node;
 }

 const icons={
   Overview:"M3 12H21 M12 3V21 M5 5H19V19H5Z",
   Intelligence:"M12 3L21 12L12 21L3 12Z M8 12H16 M12 8V16",
   Missions:"M12 3V7 M12 17V21 M3 12H7 M17 12H21 M7 7H17V17H7Z",
   Repository:"M6 3V18 M6 7H15V12 M15 12L12 9 M15 12L18 9 M3 18H9",
   Pipelines:"M4 4H10V10H4Z M14 14H20V20H14Z M10 7H17V14",
   Security:"M12 3L20 6V12Q20 17 12 21Q4 17 4 12V6Z M8 12L11 15L16 9",
   Changes:"M4 7H20 M4 17H20 M8 3V11 M16 13V21",
   Performance:"M3 18H21 M4 15L9 10L13 14L20 5",
   Releases:"M4 8L12 3L20 8V17L12 21L4 17Z M4 8L12 12L20 8 M12 12V21",
   Applications:"M4 4H20V20H4Z M4 9H20 M9 4V20"
 };

 function icon(name){

   const svg=document.createElementNS(NS,"svg");

   svg.setAttribute("viewBox","0 0 24 24");
   svg.setAttribute("class","nav-glyph");
   svg.setAttribute("fill","none");
   svg.setAttribute("stroke","currentColor");
   svg.setAttribute("stroke-width","1.35");
   svg.setAttribute("stroke-linecap","round");
   svg.setAttribute("stroke-linejoin","round");
   svg.setAttribute("aria-hidden","true");

   const path=document.createElementNS(NS,"path");

   path.setAttribute(
     "d",icons[name]||icons.Overview
   );

   svg.append(path);

   return svg;
 }

 const groups=[
   ["OPERATIONS",["Overview","Intelligence","Missions"]],
   ["ENGINEERING",["Repository","Pipelines","Performance"]],
   ["ASSURANCE",["Security","Changes"]],
   ["DELIVERY",["Releases","Applications"]]
 ];

 const buttons=new Map(
   [...nav.querySelectorAll("[data-view]")]
   .map(button=>[button.dataset.view,button])
 );

 nav.replaceChildren();

 for(const [group,names] of groups){

   E("div",group,nav,"nav-group");

   for(const name of names){

     const button=buttons.get(name);

     if(!button)continue;

     button.replaceChildren();

     button.append(icon(name));

     E("span",name,button);

     nav.append(button);

     buttons.delete(name);
   }
 }

 for(const button of buttons.values()){
   nav.append(button);
 }

 const tools=document.createElement("div");
 tools.className="chronos-header-tools";

 launch.before(tools);
 tools.append(launch);

 const trigger=E(
   "button",null,tools,"chronos-command-trigger"
 );

 E("span","Commands",trigger);
 E("span","Ctrl K",trigger,"chronos-key");

 const focus=E("button","Focus mode",tools);
 focus.id="focus-mode";

 focus.onclick=()=>{

   const active=document.body.classList.toggle(
     "chronos-focus"
   );

   focus.textContent=active?
     "Exit focus":"Focus mode";

   focus.setAttribute(
     "aria-pressed",String(active)
   );
 };

 const dialog=E("dialog",null,document.body,"chronos-palette");

 const top=E("div",null,dialog,"palette-top");

 E("small","CHRONOS / COMMAND INTERFACE",top);

 const close=E("button","Close",top);
 close.onclick=()=>dialog.close();

 const search=E("input",null,dialog,"palette-search");

 search.placeholder="Search engineering workspaces...";
 search.setAttribute("aria-label","Search commands");

 const results=E("div",null,dialog,"palette-results");

 const footer=E("div",null,dialog,"palette-footer");

 E("small","ENTER TO OPEN",footer);
 E("small","ESC TO CLOSE",footer);

 let active=0;
 let commands=[];

 function navigate(name){

   if(workspace.hidden){
     launch.click();
   }

   const button=[...nav.querySelectorAll("[data-view]")]
     .find(node=>node.dataset.view===name);

   if(button)button.click();

   dialog.close();

   window.scrollTo({
     top:0,
     behavior:"instant"
   });
 }

 function render(){

   results.replaceChildren();

   const query=search.value.trim().toLowerCase();

   commands=groups.flatMap(([group,names])=>
     names.map(name=>({name,group}))
   ).filter(item=>
     (item.name+" "+item.group)
     .toLowerCase()
     .includes(query)
   );

   active=Math.max(
     0,Math.min(active,commands.length-1)
   );

   commands.forEach((command,index)=>{

     const button=E(
       "button",null,results,"palette-result"
     );

     button.classList.toggle(
       "is-selected",index===active
     );

     E("span",command.name,button);
     E("small",command.group,button);

     button.onclick=()=>navigate(command.name);
   });

   if(!commands.length){
     E("p","No matching workspace.",results);
   }
 }

 function open(){

   if(dialog.open)return;

   search.value="";
   active=0;

   render();
   dialog.showModal();
   search.focus();
 }

 trigger.onclick=open;

 search.oninput=()=>{
   active=0;
   render();
 };

 search.onkeydown=event=>{

   if(event.key==="ArrowDown"){

     event.preventDefault();

     active=Math.min(
       commands.length-1,active+1
     );

     render();
   }

   if(event.key==="ArrowUp"){

     event.preventDefault();

     active=Math.max(0,active-1);

     render();
   }

   if(event.key==="Enter"&&commands[active]){

     event.preventDefault();

     navigate(commands[active].name);
   }

   results.querySelector(".is-selected")
     ?.scrollIntoView({block:"nearest"});
 };

 document.addEventListener("keydown",event=>{

   if(
     (event.ctrlKey||event.metaKey)&&
     event.key.toLowerCase()==="k"
   ){

     event.preventDefault();

     if(dialog.open){
       dialog.close();
     }else{
       open();
     }
   }
 });

});
