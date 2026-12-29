const copy={
 heading:"Follow the walked route",
 info:"The diagram shows a measured corridor with three spurs. Lengths follow every bend to a protected exit. The common path ends where independent routes separate. A serviced ABC unit is checked by walked distance, including the interior of each link.",
 limits:screeningNote+" This UBBL Part VII comparison cannot certify fire resistance, evacuation strategy, stair capacity or safe rescue access. Confirm the state rules and occupancy class.",
 register:"Room, detector and travel register",
 pass:"The measured travel, independent exit, detection and equipment checks pass for the selected study."
};
const groups=[
 ["Use and doors",true,[
  ["use","Purpose group","homestay",[["landed","Landed house · level 2"],["homestay","Homestay · level 2"],["office","Office · level 3"]]],
  ["extra","Extra people in main room",0,[0,160,1],"people"],
  ["sprinklers","Sprinkler system verified",false],
  ["width","Door clear width",1000,[650,1600,10]],
  ["swing","Swing","out",[["out","Outward"],["in","Inward"]]],
  ["access","Second exit available",true],["separate","Independent discharge routes",true]
 ]],
 ["Walked centrelines",true,[
  ["half","Half corridor length",9000,[6500,60000,500]],
  ["leg","Common path first leg",4000,[1000,24000,500]],
  ["tail","Last leg to remote point",3000,[1000,16000,500]]
 ]],
 ["Signs and equipment",false,[
  ["sign","KELUAR signs at turns",true],["lamp","Emergency lights at stairs",true],
  ["abc","ABC extinguisher station",2,[[2,"Centre junction"],[0,"First exit"],[7,"Remote room"]]],
  ["service","Extinguisher serviced",true],["linked","Detectors interconnected",true],
  ["alarms","Main room detector count","auto",[["auto","Design count"],...["0","1","2","3","4","5","6"].map(v=>[v,v+" units"])]],
  ["smoke","Photoelectric smoke in hall",true]
 ]],
 ["Residential rooms",false,[
  ["heat","Kitchen heat detector",true],["window","Bedroom escape window",true],
  ["clearW","Clear opening width",700,[250,1200,10]],["clearH","Clear opening height",900,[250,1400,10]],
  ["sill","Finished sill height",900,[550,1500,10]],["safe","Safe rescue access verified",true]
 ]]
];
const faults={access:false,extra:55,swing:"in",leg:14000,clearW:380,sill:1300,heat:false,sign:false,lamp:false,service:false};
function measurements(base,v){
 const s=structuredClone(v.use==="office"?officeExample:base);
 s.use=v.use;s.sprinklered=v.sprinklers;
 const x=v.half,u=v.leg;
 s.nodes_mm=[[0,0],[3000,0],[x,0],[2*x-3000,0],[2*x,0],[x,u],[x+4000,u],[x+4000,u+v.tail],[3000,4500]];
 for(const door of s.exits)Object.assign(door,{clear_mm:v.width,swing:v.swing});
 s.exits[1].available=v.access;s.exits[1].route_group=v.separate?2:1;
 s.keluar_signs=v.sign?s.keluar_signs:[0,4];
 if(!v.lamp)s.emergency_lights=s.emergency_lights.filter(i=>!s.stairs.includes(i));
 Object.assign(s.extinguishers[0],{node:v.abc,serviced:v.service});
 for(const room of s.rooms)room.interconnected=v.linked;
 if(!v.smoke)s.rooms[0].detector="none";
 s.rooms[1].people+=v.extra;
 if(v.alarms!=="auto")s.rooms[1].detectors=Number(v.alarms);
 if(v.use!=="office"){
  if(!v.heat)s.rooms[2].detector="photoelectric";
  s.rooms[1].window=v.window?{clear_width_mm:v.clearW,clear_height_mm:v.clearH,sill_mm:v.sill,operable:true,safe_landing:v.safe}:null;
 }
 return s;
}
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
function routes(graph,source){
 const d=graph.map(()=>Infinity),parent=graph.map(()=>null),done=new Set();
 d[source]=0;
 for(const _ of graph){
  let i=-1;
  for(let j=0;j<graph.length;j++)if(!done.has(j)&&(i===-1||d[j]<d[i]))i=j;
  done.add(i);
  for(const [j,w] of graph[i]){
   if(d[i]+w<d[j]){d[j]=d[i]+w;parent[j]=i;}
  }
 }
 return {d,parent};
}
function worst(links,d){
 if(!d.length)return [null,null];
 let best=-1,point=null;
 for(const [a,b,w] of links){
  const x=Math.min(w,Math.max(0,(d[b]+w-d[a])/2)),value=Math.min(d[a]+x,d[b]+w-x);
  if(value>best){best=value;point=[a,b,x];}
 }
 return [best,point];
}
function evaluate(s){
 const a=audit(),{check,metrics:m,checks}=a,rooms=[],points=s.nodes_mm,graph=points.map(()=>[]);
 const links=s.links.map(([i,j])=>{
  const dist=distance(points[i],points[j]);graph[i].push([j,dist]);graph[j].push([i,dist]);
  return [i,j,dist];
 }).sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
 for(const [i,room] of s.rooms.entries()){
  const id="R"+pad(i+1),first=checks.length,p=room.purpose,heat=p==="kitchen",type=heat?"heat":"photoelectric";
  const factor=loadM2[p],occupants=Math.max(room.people,factor?Math.ceil(room.area_m2/factor):0,p==="bedroom"?2:0);
  const devices=Math.ceil(room.area_m2/(heat?30:60));
  check("DETECTOR_TYPE",room.detector===type,room.detector,"Provide "+type+" detection.",[heat?"heat":"smoke"],id);
  check("DETECTOR_COVERAGE",room.detectors>=devices,room.detectors+" / "+devices,"Check detector count and spacing.",["alarms"],id);
  check("INTERCONNECTION",room.interconnected,room.interconnected?"Linked":"Isolated","Verify interconnected alarms.",["linked"],id);
  const w=room.window;
  let clear=null;
  if(p==="bedroom"){
   check("BEDROOM_ESCAPE",Boolean(w),w?"Present":"Missing","Review an emergency escape window.",["window"],id);
   if(w){
    clear=w.clear_width_mm*w.clear_height_mm/1e6;
    check("WINDOW_WIDTH",w.clear_width_mm>=450,mm(w.clear_width_mm),"Allow at least 450 mm clear width.",["clearW"],id);
    check("WINDOW_HEIGHT",w.clear_height_mm>=450,mm(w.clear_height_mm),"Allow at least 450 mm clear height.",["clearH"],id);
    check("WINDOW_AREA",minimum(clear,.33),signed(clear,"m²"),"Allow a 0.33 m² opening.",["clearW","clearH"],id);
    check("WINDOW_SILL",w.sill_mm<=1100,mm(w.sill_mm),"Keep the sill within 1,100 mm.",["sill"],id);
    check("WINDOW_ACCESS",w.operable&&w.safe_landing,w.safe_landing?"Verified":"Review","Verify operation and safe rescue access.",["safe"],id);
   }
  }
  rooms.push({id,node:room.node,purpose:p,occupants,area_m2:room.area_m2,detector:room.detector,detectors:room.detectors,
   required_detectors:devices,window_m2:clear,status:checks.slice(first).every(c=>c.ok)?"PASS":"HOLD"});
 }
 const people=sum(rooms.map(r=>r.occupants)),required=s.use==="landed"&&s.level<=2&&people<30?1:2;
 const usable=[],ends=[],width=s.use==="landed"?850:900;
 for(const [i,door] of s.exits.entries()){
  const id="E"+pad(i+1),ready=door.available&&door.protected,swing=people<50||door.swing==="out";
  ends.push(door.node);
  check("EXIT_AVAILABLE",ready,ready?"Usable":"Unavailable","Provide an unobstructed protected approach.",["access"],id);
  check("EXIT_WIDTH",door.clear_mm>=width,mm(door.clear_mm),"Check at least "+width+" mm usable width.",["width"],id);
  check("EXIT_SWING",swing,door.swing,"Provide outward swing at 50 occupants.",["swing","extra"],id);
  if(ready&&swing&&door.clear_mm>=width)usable.push(door);
 }
 const paths=usable.map(e=>routes(graph,e.node));
 const pairs=[];
 for(const [i,e] of usable.entries())for(let j=i+1;j<usable.length;j++){
  const f=usable[j];
  if(e.route_group!==f.route_group&&distance(points[e.node],points[f.node])-(e.clear_mm+f.clear_mm)/2>=5000)pairs.push([i,j]);
 }
 const independent=pairs.length?2:Math.min(1,usable.length),groups=new Map();
 for(const door of usable)groups.set(door.route_group,Math.max(groups.get(door.route_group)??0,door.clear_mm));
 const provided=sum(Array.from(groups.values()));
 check("INDEPENDENT_EXITS",independent>=required,independent+" / "+required,"Separate escape routes and check the 5 m clear gap.",["separate","access","width"]);
 check("AGGREGATE_WIDTH",provided>=Math.ceil(people/100)*550,mm(provided),"Verify aggregate discharge capacity.",["width","extra"]);
 const closest=traces=>traces.length?points.map((_,i)=>Math.min(...traces.map(t=>t.d[i]))):[];
 const nearest=closest(paths),[travel,travelPoint]=worst(links,nearest);
 const common=points.map((_,i)=>{
  if(!pairs.length)return nearest[i]??null;
  const traces=paths.map(({d,parent})=>{
   const hops=new Map();
   for(let j=i;j!==null;j=parent[j])hops.set(j,d[i]-d[j]);
   return hops;
  });
  return Math.min(...pairs.map(([a,b])=>Math.max(...Array.from(traces[a].keys()).filter(j=>traces[b].has(j)).map(j=>traces[a].get(j)))));
 });
 const dead=pairs.length?Math.max(...common):travel,limits=limitsM[s.use],maxTravel=limits[Number(s.sprinklered)]*1000,maxCommon=limits[2]*1000;
 check("TRAVEL_DISTANCE",travel!==null&&travel<=maxTravel+1e-7,signed(travel,"mm"),"Check the longest walk to an available exit.",["half","leg","tail","access"]);
 check("DEAD_END",dead!==null&&dead<=maxCommon+1e-7,signed(dead,"mm"),"Reduce one-way travel to a genuine split.",["leg","tail","access","separate"]);
 const stations=new Set([...s.stairs,...ends]);
 graph.forEach((list,i)=>{
  if(list.length>2||list.length===2&&[0,1].every(k=>points[list[0][0]][k]!==points[list[1][0]][k]))stations.add(i);
 });
 const needed=Array.from(stations).sort((a,b)=>a-b);
 for(const [code,nodes,msg,field] of [["KELUAR",s.keluar_signs,"Provide KELUAR signs at route changes and exits.","sign"],
  ["EMERGENCY_LIGHT",s.emergency_lights,"Check emergency lighting at turns, exits and stairs.","lamp"]]){
  const missing=needed.filter(i=>!nodes.includes(i));
  check(code,!missing.length,missing.length?"Missing "+missing.join(", "):"Present",msg,[field]);
 }
 const abc=s.extinguishers.filter(o=>o.kind==="ABC"&&o.serviced).map(o=>o.node),covered=closest(abc.map(i=>routes(graph,i)));
 const [reach,abcPoint]=worst(links,covered);
 check("ABC_REACH",reach!==null&&reach<=15000+1e-7,signed(reach,"mm"),"Provide serviced ABC coverage within 15 m walked reach.",["abc","service","leg","tail","half"]);
 for(const r of rooms){
  r.travel_mm=nearest[r.node]??null;r.common_mm=common[r.node];r.abc_mm=covered[r.node]??null;
  if(r.travel_mm===null||r.travel_mm>maxTravel+1e-7||r.common_mm>maxCommon+1e-7||r.abc_mm===null||r.abc_mm>15000+1e-7)r.status="HOLD";
 }
 Object.assign(m,{occupants:people,required_exits:required,independent_exits:independent,usable_exits:usable.length,
  travel_mm:travel,travel_limit_mm:maxTravel,dead_end_mm:dead,dead_end_limit_mm:maxCommon,abc_reach_mm:reach,required_stations:needed.length});
 return screened(a,{rooms,links,common_mm:common,travel_witness:travelPoint,abc_witness:abcPoint,needed_nodes:needed,abc_nodes:abc,usable_nodes:usable.map(e=>e.node)});
}
function schedule(r){
 const metres=x=>x===null?"N/A":dec(x/1000);
 return [csvFields,...r.rooms.map(row=>[row.id,row.purpose,dec(row.area_m2),row.occupants,metres(row.travel_mm),metres(row.common_mm),
  metres(row.abc_mm),row.detector,row.detectors,row.required_detectors,dec(row.window_m2),row.status,r.status])];
}

function draw(d,v,s,r,has){
 const {title,box,text,line,circle}=d,m=r.metrics,grey="#b8c8c5",blue="#225c7e",orange="#95560e";
 const xy=[[65,103],[188,103],[410,103],[620,103],[775,103],[410,194],[613,194],[613,276],[188,244]];
 const metres=mm=>mm===null?"No route":dec(mm/1000)+" m";
 title(14,26,"01   ESCAPE NETWORK");
 text(824,26,"LEVEL "+s.level+"   /   "+m.occupants+" PEOPLE   /   "+(s.sprinklered?"SPRINKLERED":"UNSPRINKLERED"),"end",muted,13);
 text(410,58,"CORRIDOR   ·   "+metres(v.half*2),"middle",ink,14,true);
 for(const [a,b] of r.links){
  const c=r.common_mm[a]||r.common_mm[b]?orange:blue;
  line(...xy[a],...xy[b],c,5);
 }
 for(const [i,[x,y]] of xy.entries()){
  const door=s.exits.some(door=>door.node===i),ok=r.usable_nodes.includes(i);
  const critical=r.needed_nodes.includes(i),lamp=s.emergency_lights.includes(i),sign=s.keluar_signs.includes(i);
  const c=door&&!ok||critical&&(!lamp||!sign)?bad:door?good:ink;
  circle(x,y,12,c,c);text(x,y+4,i,"middle",paper,12,true);
  if(critical){
   box(x-15,y-32,20,13,sign?good:bad,"none");text(x-5,y-22,sign?"K":"×","middle",paper,11,true);
   circle(x+13,y-25,6,lamp?"#f7c64d":paper,lamp?orange:bad,1.5);
   if(!lamp)line(x+9,y-29,x+17,y-21,bad,1.5);
  }
  if(door)text(x,y+34,ok?"EXIT":"HOLD","middle",c,15,true);
  if(r.abc_nodes.includes(i))text(x+21,y-15,"ABC","start",bad,13,true);
 }
 text(188,272,s.rooms[2].purpose.toUpperCase(),"middle",ink,13,true);
 text(198,181,"4.5 m","start",muted,13);
 text(398,152,metres(v.leg),"end",muted,13);
 text(511,186,"4 m","middle",muted,13);
 text(628,240,metres(v.tail),"start",muted,13);
 text(635,282,s.rooms[1].purpose.toUpperCase(),"start",ink,13,true);
 if(v.use!=="office")text(392,201,"BEDROOM","end",ink,13,true);
 text(15,310,"K  KELUAR       ●  Emergency light       ABC  Extinguisher","start",muted,13);
 line(14,323,824,323,grey);
 title(14,351,"02   WALKED DISTANCE");
 const data=[["Travel",m.travel_mm,m.travel_limit_mm],["One way",m.dead_end_mm,m.dead_end_limit_mm],["ABC reach",m.abc_reach_mm,15000]];
 for(const [i,[name,value,limit]] of data.entries()){
  const y=389+i*48,cap=Math.max(value||0,limit),k=233/cap,c=value===null||value>limit?bad:good;
  text(15,y,name,"start",muted,13);
  box(104,y-12,233,13,light,"none");box(104,y-12,(value||0)*k,13,c,"none");
  line(104+limit*k,y-18,104+limit*k,y+7,ink,2);
  text(483,y,metres(value)+" / "+metres(limit),"end",c,13,true);
 }
 line(497,337,497,507,grey);title(516,351,"03   ROOM CHECKS");
 let y=385;
 for(const room of r.rooms){
  const c=room.status==="PASS"?ink:bad;
  text(516,y,room.id+" "+room.purpose,"start",c,13,true);
  text(823,y,room.detectors+" × "+room.detector,"end",c,13);
  y+=31;
 }
 safetyTable(r,"Remote room stations, routes and device counts. The gate also checks the space between stations.");
 return {note:"Schematic route, lengths in metres. Ochre marks one-way legs. Black ticks mark travel limits. The register lists bedroom opening areas.",
  readings:[["Occupants",m.occupants],["Independent",m.independent_exits+" / "+m.required_exits,"INDEPENDENT_EXITS"],
   ["Longest walk",metres(m.travel_mm),"TRAVEL_DISTANCE"],["One way",metres(m.dead_end_mm),"DEAD_END"]]};
}
