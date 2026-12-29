// All table cells come from fixed labels and numeric measurements.
const pad=(n,size=2)=>String(n).padStart(size,"0");
const csvRows=rows=>rows.map(row=>row.join(",")+"\n").join("");
function exportSheet(spec){
 if(typeof siteDrawing==="function")return siteDrawing(evaluate(spec),svg.namespaceURI);
 if(gate==="G50")return layoutSVG(evaluate(spec),svg.namespaceURI);
 const drawing=svg.cloneNode(true),space=svg.namespaceURI;
 const title=document.createElementNS(space,"title"),description=document.createElementNS(space,"desc");
 const caption=$("badge").textContent+" · "+$("summary").textContent;
 title.textContent=drawing.getAttribute("aria-label")+" · "+caption;
 description.textContent=$("diagramNote").textContent+" "+copy.limits;
 drawing.removeAttribute("aria-describedby");
 drawing.setAttribute("aria-label",title.textContent);
 drawing.setAttribute("viewBox","0 0 840 567");drawing.setAttribute("height",567);
 const background=document.createElementNS(space,"rect"),footer=document.createElementNS(space,"text");
 for(const [k,v] of Object.entries({x:0,y:525,width:840,height:42,fill:light}))background.setAttribute(k,v);
 for(const [k,v] of Object.entries({x:15,y:552,fill:ink,"font-size":15,"font-weight":"bold"}))footer.setAttribute(k,v);
 footer.textContent=caption+" · "+(typeof screeningNote==="string"?"Early screen. Obtain PE, PSP and Bomba endorsement.":gate==="G49"?"Screening only. Confirm with a licensed plumber.":"Check the survey before issue.");
 drawing.prepend(title,description);drawing.append(background,footer);
 return new XMLSerializer().serializeToString(drawing)+"\n";
}
function setup(){
 for(const [id,control] of inputs){
  const {input,unit,row,initial}=control;
  if(input.type!=="range")continue;
  const value=$(id+"Value"),field=element("input"),label=element("label"),hint=element("p");
  const caption=value.parentElement;
  caption.classList.add("entry");value.hidden=true;
  // Sliders remain useful for broad changes. Exact entry shares the same
  // native bounds and step so a typed number can never silently snap.
  if(unit==="mm"&&typeof siteDrawing!=="function")input.step=gate==="G50"?".1":"1";
  if(gate==="G51"&&(unit==="m"||unit==="m²"))input.step=".001";
  Object.assign(field,{id:id+"Exact",name:id+"Exact",type:"number",min:input.min,max:input.max,
   step:input.step,required:true,defaultValue:initial,inputMode:Number(input.step)<1?"decimal":"numeric"});
  field.setAttribute("aria-label",row.querySelector("label").textContent+" in "+unit);
  label.className="value exact";label.htmlFor=field.id;label.append(field,unit);caption.append(label);
  hint.id=id+"Hint";hint.className="sub problem";hint.hidden=true;
  hint.textContent="Enter "+field.min+" to "+field.max+" "+unit+" in steps of "+field.step+".";
  row.append(hint);
  field.addEventListener("input",()=>{
   if(field.validity.valid)input.value=field.value;
   else for(const key of ["export","saveCsv","saveDrawing"])$(key).disabled=true;
  });
  input.addEventListener("input",()=>field.value=input.value);
  Object.assign(control,{field,hint});
 }
 const button=element("button");
 button.type="button";button.id="saveCsv";button.textContent="Save CSV";
 $("saveDrawing").after(button);
 button.addEventListener("click",()=>{
  refresh();
  if(!button.disabled)save(csvRows(schedule(evaluate(read()))),slug+".csv","text/csv;charset=utf-8");
 });
 const section=element("details"),heading=element("summary"),scroll=element("div"),table=element("table");
 section.className="summary";heading.id="tableTitle";heading.textContent=copy.register;
 scroll.className="scroll";scroll.tabIndex=0;scroll.setAttribute("role","region");scroll.setAttribute("aria-labelledby",heading.id);
 table.id="quantities";scroll.append(table);section.append(heading,scroll);
 document.querySelector(".information").before(section);
}
function syncEntries(report){
 let valid=true;
 for(const {field,hint,input} of inputs.values()){
  if(!field)continue;
  if(field.validity.valid&&document.activeElement!==field)field.value=input.value;
  const invalid=!field.validity.valid,problem=input.getAttribute("aria-invalid")==="true";
  hint.hidden=!invalid;
  field.setAttribute("aria-invalid",String(invalid||problem));
  if(invalid||problem)field.setAttribute("aria-describedby",invalid?hint.id:"issues");
  else field.removeAttribute("aria-describedby");
  if(invalid)valid=false;
 }
 $("export").disabled=!valid;
 $("saveCsv").disabled=$("saveDrawing").disabled=!valid||(gate==="G50"&&!report.passed);
 if(!valid){
  show("badge",gate+" INPUT");$("badge").className="badge fail";
  show("summary","Correct the highlighted inputs. The drawing retains their last valid values.");
  show("compact","Check inputs");$("compact").classList.add("problem");
 }
}
function tableView(rows,description){
 const caption=element("caption"),head=element("thead"),body=element("tbody");
 caption.textContent=description;
 rows.forEach((row,j)=>{
  const tr=element("tr");
  row.forEach((value,i)=>{
   const cell=element(!j||!i?"th":"td");
   if(!j||!i)cell.scope=j?"row":"col";
   cell.textContent=value;
   if(value==="CLASH"||value==="HOLD")cell.className="problem";
   tr.append(cell);
  });
  (j?body:head).append(tr);
 });
 $("quantities").replaceChildren(caption,head,body);
}
