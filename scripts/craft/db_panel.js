const copy={
 heading:"Read the phase and rail schedule",
 info:"The pale bar represents connected current. The solid bar is diversified demand. Each phase includes all its three-phase poles. Circuits sort by current, then exchange positions to reduce overload and phase spread. Open the circuit register for individual cable checks.",
 limits:"A coordination study only. Confirm the incoming supply, actual cable routing and grouping, earthing, fault levels and manufacturer data with a competent electrical designer. The commercial example assumes simultaneous operation.",
 pass:"The board has the required spare modules. Demand, balance, circuit protection and voltage drops meet the selected checks."
};
const options=(arr,unit="")=>arr.map(v=>[v,String(v)+unit]);
const groups=[
 ["Incomer and enclosure",true,[
  ["supply","Supply","tpn_60",[["tpn_60","3 phase · 60 A"],["tpn_100","3 phase · 100 A"],["single_63","1 phase · 63 A"],["single_100","1 phase · 100 A"]]],
  ["ways","Enclosure",54,options(enclosures," ways")],
  ["size","Schedule","house",[["compact","Compact · 4 circuits"],["house","House · 15 circuits"],["extended","Extended · 21 circuits"]]],
  ["use","Diversity basis","residential",[["residential","Household"],["commercial","Commercial · full load"]]],
  ["balance","Maximum phase spread",12,[10,15,1],"%"],
  ["pinned","Pin 1P circuits to L1",false],
  ["scheme","Protection","rcbo",[["rcbo","Individual RCBOs"],["split","RCCB bus + dedicated RCBOs"]]]
 ]],
 ["EV charging point",true,[
  ["charger","Charger","ev_11",[["ev_7","7 kW · 32 A · 1P"],["ev_11","11 kW · 16 A · 3P"],["ev_22","22 kW · 32 A · 3P"]]],
  ["trip","EV RCD","A",[["A","Type A"],["B","Type B"],["AC","Type AC"],["none","Absent"]]],
  ["dc","Built-in 6 mA RDC-DD",true],
  ["ma","EV sensitivity",30,options([10,30,100]," mA")],
  ["separate","Dedicated EV circuit",true],
  ["breaker","Breaker",16,options([10,16,20,25,32,40,50,63]," A")],
  ["cable","Copper section",6,options(areas," mm²")],
  ["run","One-way EV run",31,[3,125,1],"m"],
  ["ins","Insulation","xlpe",[["pvc","PVC"],["xlpe","XLPE"]]],
  ["method","B2 routing","conduit",[["conduit","Conduit"],["trunking","Trunking"]]]
 ]],
 ["Protection and installation",false,[
  ["ambient","Ambient temperature",35,[25,60,5],"°C"],
  ["grouping","EV grouping factor",1,[.5,1,.05],""],
  ["feeder","Upstream drop",.5,[0,4,.1],"%"],
  ["isolator","Main isolator",100,options([40,63,100,125]," A")],
  ["busbar","Busbar rating",125,options([60,80,100,125,160]," A")],
  ["spd","Type 2 surge device",true],
  ["bath","Wet-zone sensitivity",10,options([10,30,100]," mA")],
  ["lights","First lighting run",23,[5,180,1],"m"]
 ]]
];
const faults={ways:36,pinned:true,charger:"ev_22",trip:"A",dc:false,breaker:32,cable:4,run:95,ins:"pvc",bath:30,ambient:40};
function measurements(base,v){
 const s=structuredClone(base),[n]=supplies[v.supply];
 Object.assign(s,{supply:v.supply,use:v.use,enclosure_ways:v.ways,max_imbalance_pct:v.balance,ambient_c:v.ambient,
  upstream_drop_pct:v.feeder,isolator_a:v.isolator,isolator_poles:n+1,busbar_a:v.busbar,spd_poles:v.spd?n+1:0,spd_type:v.spd?2:0});
 const charge=s.circuits.pop(),[p,watts]=ev[v.charger];
 if(v.size==="compact")s.circuits=s.circuits.slice(0,3);
 if(v.size==="extended")s.circuits.push(...s.circuits.slice(0,6).map(c=>structuredClone(c)));
 s.circuits[0].length_m=v.lights;
 if(v.scheme==="split")s.rccbs=[{poles:n+1,rcd_type:"A",rcd_ma:30,rated_a:100}];
 for(const c of s.circuits){
  if(["wet","bath","pool"].includes(c.zone))c.rcd_ma=v.bath;
  else if(v.scheme==="split")c.rccb=0;
  if(v.pinned)c.phase=1;
 }
 Object.assign(charge,{kind:v.charger,phases:p,watts,area_mm2:v.cable,length_m:v.run,insulation:v.ins,
  installation:v.method,breaker_a:v.breaker,group_factor:v.grouping,rcd_type:v.trip,rcd_ma:v.ma,
  dedicated:v.separate,dc_detection_ma:v.dc?6:0});
 s.circuits.push(charge);
 return s;
}
const sum=values=>values.reduce((a,b)=>a+b,0);
const pad=i=>String(i+1).padStart(2,"0");
function demand(rows,ids,use){
 const grouped={},values={};
 for(const i of ids){
  const r=rows[i];values[i]=r.ib_a;
  (grouped[r.kind]??=[]).push(i);
 }
 if(use==="commercial"){
  for(const i of ids)values[i]*=rows[i].utilisation;
  return values;
 }
 for(const [kind,members] of Object.entries(grouped)){
  if(kind==="lighting"){for(const i of members)values[i]*=.66;}
  else if(kind==="power"||kind==="cooking"){
   const total=sum(members.map(i=>values[i]-5*rows[i].control_socket));
   const md=Math.min(total,10)+Math.max(0,total-10)*(kind==="power"?.5:.3);
   for(const i of members){
    const socket=5*rows[i].control_socket;
    values[i]=(values[i]-socket)*md/total+socket;
   }
  }else if(kind==="sockets"||kind==="instant_heater"){
   const ordered=members.slice().sort((a,b)=>values[b]-values[a]||a-b);
   for(const i of ordered.slice(kind==="sockets"?1:2))values[i]*=kind==="sockets"?.4:.25;
  }
 }
 return values;
}
function better(a,b){
 for(let i=0;i<a.length;i++)if(a[i]!==b[i])return a[i]<b[i];
 return false;
}
function assign(rows,phases,use,main,busbar,limit){
 let sets=Array.from({length:phases},()=>[]);const free=[],cache=new Map();
 for(const [i,r] of rows.entries()){
  if(r.phases===3)sets.forEach(g=>g.push(i));
  else if(r.lock)sets[r.lock-1].push(i);
  else free.push(i);
 }
 const loads=g=>{
  const ids=g.slice().sort((a,b)=>a-b),key=ids.join(",");
  if(!cache.has(key))cache.set(key,[sum(Object.values(demand(rows,ids,use))),sum(ids.map(i=>rows[i].ib_a))]);
  return cache.get(key);
 };
 for(const i of free.slice().sort((a,b)=>rows[b].ib_a-rows[a].ib_a||a-b)){
  let smallest=0;
  sets.forEach((g,p)=>{if(better(loads(g),loads(sets[smallest])))smallest=p;});
  sets[smallest].push(i);
 }
 function score(list){
  const pairs=list.map(loads),md=pairs.map(p=>p[0]),full=pairs.map(p=>p[1]),high=Math.max(...md);
  const spread=100*(high-Math.min(...md))*phases/sum(md);
  return [Math.max(0,high-main)+Math.max(0,Math.max(...full)-busbar),Math.max(0,spread-limit),
    high,spread,Math.max(...full)-Math.min(...full)].map(n=>Math.floor(n*1e6+.5));
 }
 let best=score(sets);
 for(let pass=0;phases>1&&pass<Math.min(free.length,12);pass++){
  let replacement=null;
  const phase={};sets.forEach((g,p)=>g.forEach(i=>phase[i]=p));
  for(const [j,i] of free.entries()){
   const a=phase[i],dest=sets.map((_,p)=>[p,null]).concat(free.slice(j+1).map(k=>[phase[k],k]));
   for(const [b,k] of dest){
    if(a===b)continue;
    const trial=sets.map(g=>g.slice());
    trial[a].splice(trial[a].indexOf(i),1);trial[b].push(i);
    if(k!==null){trial[b].splice(trial[b].indexOf(k),1);trial[a].push(k);}
    const rank=score(trial);
    if(better(rank,best)){replacement=trial;best=rank;}
   }
  }
  if(!replacement)break;
  sets=replacement;
 }
 return sets.map(g=>g.sort((a,b)=>a-b));
}
function pack(items,ways){
 const columns=ways===24?12:18,devices=[];
 let cursor=0;
 for(const [device,poles] of items){
  const left=columns-cursor%columns;
  if(left<poles)cursor+=left;
  devices.push({device,poles,rail:Math.floor(cursor/columns)+1,first:cursor+1,last:cursor+poles});
  cursor+=poles;
 }
 return {devices,end:cursor,columns};
}

function evaluate(s){
 const {metrics:m,check,finish,checks}=audit(),[n,main]=supplies[s.supply],items=[];
 const amps=x=>x.toFixed(2)+" A";
 check("MAIN_SWITCH",s.isolator_a>=main,amps(s.isolator_a),"Review the main isolator rating.",["isolator"]);
 check("ISOLATOR_POLES",s.isolator_poles===n+1,s.isolator_poles+" poles","Isolate all required poles.",["supply"]);
 check("SURGE_PROTECTION",s.spd_type===2&&s.spd_poles===n+1,"Type "+s.spd_type,"Provide Type 2 surge protection.",["spd"]);
 if(s.isolator_poles)items.push(["MAIN",s.isolator_poles]);
 if(s.spd_poles)items.push(["SPD",s.spd_poles]);
 for(const [j,bus] of s.rccbs.entries()){
  const valid=s.circuits.some(c=>c.rccb===j)&&bus.poles===n+1&&bus.rcd_type!=="none"&&bus.rcd_ma>0&&bus.rated_a>=main;
  check("RCCB_BUS",valid,bus.poles+"P · "+amps(bus.rated_a),"Size the split bus to the incomer.",["scheme"],"R"+pad(j));
 }
 const rows=s.circuits.map((c,i)=>{
  const id="C"+pad(i),p=c.phases,pf=c.power_factor,isEV=c.kind in ev;
  const protect=c.rccb===null?c:s.rccbs[c.rccb];
  const ma=protect.rcd_ma,trip=protect.rcd_type,limit=["bath","pool","wet"].includes(c.zone)?10:30;
  const service=ev[c.kind],breaker=c.breaker_a;
  const ib=Math.max(c.watts/(p===1?230:Math.sqrt(3)*400)/pf,c.rated_a??0,isEV?service[2]:0)+(c.control_socket?5:0);
  check("SUPPLY_PHASES",p<=n,p+"P","Choose a three-phase supply for three-phase loads.",["supply","charger"],id);
  check("RESIDUAL_CURRENT",trip!=="none"&&ma>0&&ma<=limit,ma+" mA","Confirm the residual protection for this location.",isEV?["ma","trip"]:["bath"],id);
  if(isEV){
   check("EV_RATING",p===service[0]&&c.watts===service[1],c.watts+" W","Coordinate the EV profile.",["charger"],id);
   check("EV_DC_PROTECTION",trip==="B"||trip==="A"&&c.dc_detection_ma>0&&c.dc_detection_ma<=6,trip+" · "+c.dc_detection_ma+" mA DC",
     "Use Type B or Type A with verified built-in 6 mA DC detection.",["dc","trip"],id);
   check("EV_DEDICATED",c.dedicated&&(c.rccb===null||s.circuits.filter(a=>a.rccb===c.rccb).length===1),
     c.dedicated?"Dedicated":"Shared","Give the charging point an individual protected circuit.",["separate"],id);
  }
  const factor=correction[c.insulation][temperatures.findIndex(t=>t>=s.ambient_c)];
  const iz=a=>ampacity[c.insulation][p][areas.indexOf(a)]*factor*c.group_factor;
  const drop=a=>100*(p===1?2:Math.sqrt(3))*ib*c.length_m*(23.7*pf/a+.08*Math.sqrt(1-pf*pf))/1000/(p===1?230:400)+s.upstream_drop_pct;
  const maxDrop=c.kind==="lighting"?3:5,capacity=iz(c.area_mm2),loss=drop(c.area_mm2);
  const size=minimum(breaker,ib)?areas.find(a=>minimum(iz(a),breaker)&&drop(a)<=maxDrop+1e-9)??null:null;
  check("BREAKER_LOAD",minimum(breaker,ib),amps(ib)+" / "+breaker+" A","Review Ib against the protective rating.",isEV?["breaker","charger"]:[],id);
  check("CABLE_CAPACITY",minimum(capacity,breaker),amps(capacity),"Check the derated conductor capacity.",
    isEV?["breaker","cable","ins","grouping","ambient"]:["ambient"],id);
  check("VOLTAGE_DROP",loss<=maxDrop+1e-9,loss.toFixed(2)+"% / "+maxDrop+"%","Review the run, feeder and copper area.",
    isEV?["feeder","run","cable"]:i===0?["feeder","lights"]:["feeder"],id);
  return {id,kind:c.kind,watts:c.watts,phases:p,lock:c.phase,power_factor:pf,ib_a:ib,breaker_a:breaker,rccb:c.rccb,
   rcd_type:trip,rcd_ma:ma,control_socket:Boolean(c.control_socket),utilisation:c.utilisation??1,
   dc_detection_ma:isEV?c.dc_detection_ma:null,dedicated:isEV?c.dedicated:null,
   length_m:c.length_m,area_mm2:c.area_mm2,insulation:c.insulation,installation:c.installation,
   temperature_factor:factor,group_factor:c.group_factor,iz_a:capacity,drop_pct:loss,limit_pct:maxDrop,min_area_mm2:size,modules:p+Number(c.rccb===null)};
 });
 for(const group of [...s.rccbs.keys(),null]){
  if(group!==null)items.push(["R"+pad(group),s.rccbs[group].poles]);
  for(const r of rows)if(r.rccb===group)items.push([r.id,r.modules]);
 }
 const sets=assign(rows,n,s.use,main,s.busbar_a,s.max_imbalance_pct),currents=[],connected=[];
 sets.forEach((ids,p)=>{
  const values=demand(rows,ids,s.use);
  currents.push(sum(Object.values(values)));connected.push(sum(ids.map(i=>rows[i].ib_a)));
  for(const i of ids){rows[i].phase=rows[i].phases===3?"3P":"L"+(p+1);rows[i].md_a=values[i];}
 });
 const high=Math.max(...currents),spread=100*(high-Math.min(...currents))*n/sum(currents);
 const kva=key=>sum(rows.map(r=>r[key]*(r.phases===1?230:Math.sqrt(3)*400)))/1000;
 const apparent=kva("md_a");
 check("MAIN_DEMAND",high<=main+1e-9,amps(high),"Review the largest phase and incoming rating.",["supply","size","pinned"]);
 check("BUSBAR_RATING",minimum(s.busbar_a,Math.max(main,...connected)),amps(s.busbar_a),"Check the full connected load on each phase.",["busbar","pinned"]);
 check("PHASE_IMBALANCE",spread<=s.max_imbalance_pct+1e-9,spread.toFixed(2)+"%","Release phase locks or review the load mix.",["pinned","balance","charger"]);
 if(n===1)check("SINGLE_PHASE_MD",apparent<=12+1e-9,apparent.toFixed(2)+" kVA","Review the 12 kVA supply threshold with the utility.",["size","supply"]);
 const ways=s.enclosure_ways,{devices,end,columns}=pack(items,ways),used=sum(items.map(item=>item[1])),spare=ways-used;
 const recommended=enclosures.find(v=>used<=.8*v&&pack(items,v).end<=v)??null;
 check("RAIL_FIT",end<=ways,end+" / "+ways,"Keep multipole devices on one rail.",["ways","scheme"]);
 check("SPARE_WAYS",spare>=Math.ceil(.2*ways),spare+" / "+Math.ceil(.2*ways),"Allow at least 20% spare modules.",["ways","size"]);
 for(const r of rows){
  r.status=checks.some(c=>!c.ok&&c.target===r.id)?"CLASH":"PASS";
  const slot=devices.find(d=>d.device===r.id);
  Object.assign(r,{first_way:slot.first,last_way:slot.last,rail:slot.rail});
 }
 Object.assign(m,{phases:n,incoming_a:main,circuit_count:rows.length,connected_kw:sum(rows.map(r=>r.watts))/1000,
  connected_kva:kva("ib_a"),md_kw:sum(rows.map(r=>r.watts*r.md_a/r.ib_a))/1000,md_kva:apparent,
  max_phase_a:high,main_margin_a:main-high,imbalance_pct:spread,ways,used_ways:used,spare_ways:spare,
  spare_pct:100*spare/ways,recommended_ways:recommended,rail_end:end,max_drop_pct:Math.max(...rows.map(r=>r.drop_pct))});
 return finish({phase_currents_a:currents,phase_connected_a:connected,circuits:rows,devices,columns});
}
function csvRow(r,board){
 return [r.id,r.kind,r.phase,r.watts,r.ib_a.toFixed(3),r.md_a.toFixed(3),r.breaker_a,r.iz_a.toFixed(3),r.area_mm2,r.insulation,r.length_m,
  r.drop_pct.toFixed(3),r.limit_pct,r.rcd_type,r.rcd_ma,r.rccb===null?"RCBO":"R"+pad(r.rccb),r.modules,r.status,
  r.rail,r.first_way,r.last_way,r.dc_detection_ma??"",r.dedicated===null?"":Number(r.dedicated),r.min_area_mm2??"",board];
}
function panelCSV(report){
 const rows=report.circuits.map(row=>csvRow(row,report.passed?"PASS":"CLASH"));
 return [csvFields,...rows].map(row=>row.join(",")+"\r\n").join("");
}
function setup(){
 $("export").textContent="Input JSON";
 for(const [id,label] of [["scheduleJSON","Schedule JSON"],["exportCsv","Save CSV"]]){
  const btn=element("button");btn.id=id;btn.type="button";btn.textContent=label;
  btn.addEventListener("click",()=>{
   const r=evaluate(read());
   if(id==="exportCsv")save(panelCSV(r),"circuits.csv","text/csv;charset=utf-8");
   else save(JSON.stringify({gate:"G47",status:r.passed?"PASS":"CLASH",...r},null,2)+"\n","board-report.json","application/json");
  });
  $("export").parentElement.append(btn);
 }
 const area=element("details"),caption=element("summary"),wrap=element("div"),table=element("table");
 area.className="summary";area.open=true;caption.textContent="Circuit register · A, mm² and %";caption.id="branchTitle";
 wrap.className="scroll";wrap.tabIndex=0;wrap.setAttribute("role","region");wrap.setAttribute("aria-labelledby",caption.id);
 const header=table.createTHead().insertRow();
 for(const name of ["ID","Service","Phase","Ib","MD","In","Iz","Cu","Drop","Result"]){
  const th=element("th");th.scope="col";th.textContent=name;header.append(th);
 }
 table.createTBody().id="circuitList";wrap.append(table);area.append(caption,wrap);$("findings").after(area);
}
function brief(r){return [r.id,r.kind.replaceAll("_"," "),r.phase,r.ib_a.toFixed(2),r.md_a.toFixed(2),r.breaker_a,
 r.iz_a.toFixed(2),r.area_mm2,r.drop_pct.toFixed(2)+"%",r.status];}
function exportSheet(s){
 const report=evaluate(s),copy=svg.cloneNode(true),space=copy.namespaceURI;
 const height=620+report.circuits.length*24;
 copy.setAttribute("viewBox","0 0 840 "+height);copy.setAttribute("height",height);copy.removeAttribute("aria-describedby");
 const page=document.createElementNS(space,"rect");
 for(const [k,v] of Object.entries({x:0,y:525,width:840,height:height-525,fill:paper}))page.setAttribute(k,v);
 copy.append(page);
 const x=[14,73,242,314,388,458,509,566,642,750];
 const data=[["ID","SERVICE","PHASE","Ib A","MD A","In A","Iz A","mm²","DROP","CIRCUIT"],...report.circuits.map(brief)];
 for(const [j,row] of data.entries())for(const [i,value] of row.entries()){
  const text=document.createElementNS(space,"text");text.textContent=value;
  text.setAttribute("font-family","monospace");text.setAttribute("font-size",14);
  text.setAttribute("x",x[i]);text.setAttribute("y",556+j*24);text.setAttribute("fill",row.at(-1)==="CLASH"?bad:ink);copy.append(text);
 }
 const footer=document.createElementNS(space,"text");
 footer.textContent="G47 "+(report.passed?"PASS":"CLASH")+" · Design screening only. Confirm installation and protection before issue.";
 footer.setAttribute("x",14);footer.setAttribute("y",height-12);footer.setAttribute("fill",ink);footer.setAttribute("font-size",14);copy.append(footer);
 return new XMLSerializer().serializeToString(copy);
}

function draw(d,v,s,r,has){
 const {title,box,text,line}=d,m=r.metrics,grey="#b5c6c1",palette=["#1d6556","#785028","#365c90"];
 const phaseColor=name=>palette[Number(name[1])-1]??ink;
 const colors=Object.fromEntries(r.circuits.map(row=>[row.id,row.status==="CLASH"?bad:phaseColor(row.phase)]));
 title(14,25,"01   PHASE DEMAND");
 text(824,25,m.connected_kw.toFixed(2)+" kW connected · "+m.md_kva.toFixed(2)+" kVA MD","end",muted,14);
 const maximum=1.05*Math.max(m.incoming_a,...r.phase_connected_a),scale=515/maximum;
 const cap=66+m.incoming_a*scale;
 for(let i=0;i<3;i++){
  const y=63+i*36,n=r.phase_currents_a[i],load=r.phase_connected_a[i];
  text(16,y+5,"L"+(i+1),"start",n===undefined?muted:ink,14,true);
  box(66,y-11,515,22,"#f1f5f4");
  if(n===undefined){
   text(640,y+5,"Inactive","start",muted,14);continue;
  }
  const col=n>m.incoming_a?bad:palette[i];
  box(66,y-11,load*scale,22,"#cddad6");
  box(66,y-8,n*scale,16,col);
  line(cap,y-15,cap,y+15,ink,1.5);
  text(819,y+5,n.toFixed(2)+" / "+load.toFixed(2)+" A","end",col,15,true);
 }
 text(66,172,"MD / connected · limit "+m.incoming_a+" A","start",muted,13);
 text(824,172,"Spread "+m.imbalance_pct.toFixed(2)+"% · max "+v.balance+"%","end",has("PHASE_IMBALANCE")?bad:ink,14,true);
 line(14,187,824,187,grey);
 title(14,213,"02   DIN RAILS");
 const spare=m.spare_ways<0?(-m.spare_ways)+" over capacity":m.spare_ways+" spare";
 text(824,213,m.used_ways+" used · "+spare+" · "+m.ways+" ways","end",has("RAIL_FIT","SPARE_WAYS")?bad:ink,14,true);
 const cols=r.columns,rails=Math.ceil(Math.max(m.ways,m.rail_end)/cols);
 const pitch=810/cols,step=Math.min(40,156/rails);
 for(let i=0;i<m.ways;i++){
  const x=15+(i%cols)*pitch,y=230+Math.floor(i/cols)*step;
  box(x,y,pitch-2,step-4,"#edf4f1",grey,.75);
  text(x+(pitch-2)/2,y+step/2+2,i+1,"middle",muted,12);
 }
 for(const o of r.devices){
  const x=15+(o.first-1)%cols*pitch,y=230+(o.rail-1)*step,width=o.poles*pitch-2;
  const col=o.last>m.ways?bad:colors[o.device]??ink;
  box(x,y,width,step-4,col);
  for(let i=1;i<o.poles;i++)line(x+i*pitch-1,y+2,x+i*pitch-1,y+step-7,"#ffffff55");
  text(x+width/2,y+step/2+2,o.device,"middle",paper,13,true);
 }
 text(15,407,"Minimum enclosure · "+(m.recommended_ways?m.recommended_ways+" ways":"Split board"),"start",ink,14,true);
 text(824,407,(m.spare_ways<0?"Overflow":m.spare_pct.toFixed(1)+"% spare")+" · 20% required","end",has("SPARE_WAYS")?bad:good,14,true);
 line(14,420,824,420,grey);
 const charger=r.circuits.at(-1),failure=charger.status==="CLASH";
 title(14,445,"03   EV CIRCUIT");
 text(824,445,charger.watts/1000+" kW · "+charger.phase+" · "+charger.area_mm2+" mm² "+charger.insulation.toUpperCase()+
   " · "+charger.length_m+" m","end",ink,14);
 text(15,471,"Ib / In / Iz","start",muted,13);
 text(15,501,[charger.ib_a,charger.breaker_a,charger.iz_a].map(a=>a.toFixed(2)).join(" / ")+" A","start",
   charger.ib_a>charger.breaker_a||charger.breaker_a>charger.iz_a?bad:ink,15,true);
 text(307,471,"Run + feeder","start",muted,13);
 text(307,501,charger.drop_pct.toFixed(2)+"% / 5%","start",charger.drop_pct>5+1e-9?bad:ink,15,true);
 text(510,471,"Trip / DC detection","start",muted,13);
 text(510,501,v.trip+" "+v.ma+" mA · "+(v.dc?"6 mA":"—"),"start",has("EV_DC_PROTECTION")?bad:ink,14,true);
 text(824,501,charger.status,"end",failure?bad:good,15,true);
 $("circuitList").replaceChildren(...r.circuits.map(row=>{
  const tr=element("tr");
  brief(row).forEach((value,i)=>{
   const cell=element(i?"td":"th");if(!i)cell.scope="row";cell.textContent=value;
   if(row.status==="CLASH")cell.className="problem";tr.append(cell);
  });return tr;
 }));
 const cable=charger.min_area_mm2===null?"Review protection and route.":"Smallest EV section under these assumptions · "+charger.min_area_mm2+" mm².";
 return {note:cable+" Ib = design current, In = breaker and Iz = corrected capacity. Connected load is shown behind the demand bars.",
  readings:[["Max phase",m.max_phase_a.toFixed(1)+" A","MAIN_DEMAND","BUSBAR_RATING"],["Spread",m.imbalance_pct.toFixed(1)+"%","PHASE_IMBALANCE"],
  ["Spare modules",m.spare_ways,"SPARE_WAYS","RAIL_FIT"],["Max drop",m.max_drop_pct.toFixed(2)+"%","VOLTAGE_DROP"]]};
}
