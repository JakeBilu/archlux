const copy={
 heading:"Compare from the drawing outward",
 info:"The signed difference is the declaration less the measured quantity. Drift uses the measured quantity as its base. A declaration against zero scope is a hold. The register shows all eight comparisons. Export the inputs to rerun them with the Python gate.",
 limits:"This study edits a rectangular room, one cabinet and two openings. The Python gate also accepts multiple simple polygons. Check surveyed levels, actual reveals, membrane details, ceiling runs and electrical positions before issue.",
 register:"Trade schedule · drawing and declaration",
 pass:"The cabinet contacts and exposed returns agree with the drawing. All eight scheduled quantities fall within the selected tolerances."
};
const groups=[
 ["Declared trade quantities",true,[
  ["wall","Net wall finish",36.652,[25,55,.001],"m²"],
  ["waterproof","Waterproofing",20.88,[10,35,.01],"m²"],
  ["skirting","Net skirting",12.9,[8,20,.1],"m"],
  ["plaster","Plaster ceiling",12.6,[8,25,.1],"m²"],
  ["lbox","L-box",6.4,[0,10,.1],"m"],
  ["cove","Cove",6,[0,10,.1],"m"],
  ["pelmet","Curtain pelmet",1.5,[0,4,.1],"m"],
  ["points","Electrical points",6,[0,12,1],"pcs"]
 ]],
 ["Room and openings",false,[
  ["width","Plan width",4200,[4000,5200,50]],["depth","Plan depth",3000,[3000,4000,50]],
  ["height","Wall height",2700,[2400,3400,50]],["door","Door clear width",900,[750,1250,10]],
  ["reveal","Door reveal depth",100,[0,200,5]],["verified","Window dimensions verified",true]
 ]],
 ["Membrane and cabinet",false,[
  ["splash","Shower splash height",1800,[1200,2300,50]],["upturn","Dry perimeter upturn",300,[100,500,25]],
  ["kerb","Kerb height",150,[50,300,5]],["run","Cabinet width",1600,[900,1800,50]],
  ["offset","Cabinet depth",500,[300,650,10]],["flush","Recorded wall contact",1600,[0,2200,50]],
  ["returns","Recorded exposed returns",1000,[0,1500,50]]
 ]],
 ["Tolerance",false,[
  ["warning","Warn above",2,[0,3,.25],"%"],["hold","Hold above",5,[4,10,.25],"%"]
 ]]
];
const faults={wall:39,waterproof:13,skirting:14.5,points:4,returns:0,verified:false,upturn:150};
const scheduleIds=["wall","waterproof","skirting","plaster","lbox","cove","pelmet","points"];
function measurements(base,v){
 const s=structuredClone(base),r=s.rooms[0],x=v.width,y=v.depth;
 r.polygon_mm=[[0,0],[x,0],[x,y],[0,y]];r.height_mm=v.height;
 r.openings[0].width_mm=v.door;r.openings[0].reveal_mm=v.reveal;r.openings[1].verified=v.verified;
 r.wet.shower_spans[0].offset_mm=x-1200;
 r.wet.shower_height_mm=v.splash;r.wet.upturn_mm=v.upturn;r.wet.kerbs[0].height_mm=v.kerb;
 r.built_ins[0]={footprint_mm:[[x-600,y],[x-600-v.run,y],[x-600-v.run,y-v.offset],[x-600,y-v.offset]],
  flush_mm:v.flush,exposed_returns_mm:v.returns};
 r.l_box_mm=[[[200,200],[x-200,200],[x-200,y-200]]];
 r.cove_mm=[[[300,300],[x-300,300],[x-300,y-300]]];
 r.pelmet_mm=[[[x-100,750],[x-100,2250]]];
 Object.keys(trades).forEach((key,i)=>s.schedule[key]=v[scheduleIds[i]]);
 s.warning_pct=v.warning;s.hold_pct=v.hold;
 return s;
}
const distance=([x,y],[a,b])=>Math.hypot(a-x,b-y);
const trace=paths=>paths.reduce((total,path)=>total+path.slice(1).reduce((v,p,i)=>v+distance(path[i],p),0),0);
const decimal=n=>n===null?"N/A":String(Number(n.toFixed(6)));
function evaluate(s){
 const {check,checks,metrics:m,warnings,finish}=audit(),r=s.rooms[0],p=r.polygon_mm;
 const perimeter=trace([[...p,p[0]]]),floor=Math.abs(p.reduce((n,[x,y],i)=>{
  const [a,b]=p[(i+1)%p.length];return n+x*b-y*a;
 },0))/2;
 let deduction=0,reveals=0,doors=0;
 for(const item of r.openings){
  const {verified,width_mm:w,height_mm:h,kind}=item;
  check("VERIFIED_OPENING",verified,verified?"Verified":"Unverified","Verify the opening before deducting it.",["verified"],kind);
  if(!verified)continue;
  deduction+=w*h;
  reveals+=(2*h+w*(kind==="door"?1:2))*item.reveal_mm;
  if(kind==="door")doors+=w;
 }
 const wet=r.wet,shower=wet.shower_spans.reduce((n,q)=>n+q.width_mm,0);
 const kerbs=wet.kerbs.reduce((n,k)=>n+k.run_mm*k.height_mm*k.faces,0);
 check("SHOWER_HEIGHT",wet.shower_height_mm>=1800,mm(wet.shower_height_mm),"Provide at least 1,800 mm at shower walls.",["splash"]);
 check("DRY_UPTURN",wet.upturn_mm>=300,mm(wet.upturn_mm),"Allow a 300 mm dry-zone upturn.",["upturn"]);
 const cabinet=r.built_ins[0],[a,b,c,d]=cabinet.footprint_mm,flush=distance(a,b),returns=distance(b,c)+distance(d,a);
 check("CABINET_SPAN",Math.abs(cabinet.flush_mm-flush)<=.1000001,mm(flush),"Reconcile the cabinet footprint with recorded wall contact.",["flush","run"]);
 check("SKIRTING_RETURNS",Math.abs(cabinet.exposed_returns_mm-returns)<=.1000001,mm(returns),"Record both exposed cabinet ends.",["returns","offset"]);
 Object.assign(m,{wall_finish_m2:(perimeter*r.height_mm-deduction+reveals)/1e6,
  waterproofing_m2:(floor+shower*wet.shower_height_mm+(perimeter-shower)*wet.upturn_mm+kerbs)/1e6,
  skirting_m:(perimeter-doors-flush+returns)/1000,plaster_ceiling_m2:floor/1e6,
  l_box_m:trace(r.l_box_mm)/1000,cove_m:trace(r.cove_mm)/1000,pelmet_m:trace(r.pelmet_mm)/1000,
  electrical_pcs:r.electrical_points_mm.length});
 const reconciliation=Object.entries(trades).map(([key,[trade,unit]],i)=>{
  const measured=m[key],declared=s.schedule[key],difference=declared-measured;
  const drift_pct=measured?100*Math.abs(difference)/measured:declared?null:0;
  const status=drift_pct===null||drift_pct>s.hold_pct+1e-9?"HOLD":drift_pct>s.warning_pct+1e-9?"WARN":"PASS";
  const reading=drift_pct===null?"Unmeasured":drift_pct.toFixed(2)+"%";
  if(status==="WARN")warnings.push(`${trade} differs by ${reading} from the drawing.`);
  check("SCHEDULE_DRIFT",status!=="HOLD",reading,"Review the declared quantities against the drawing.",[scheduleIds[i]],trade);
  checks.at(-1).status=status;
  return {key,trade,unit,measured,declared,difference,drift_pct,status};
 });
 Object.assign(m,{room_count:1,warning_count:warnings.length,hold_count:reconciliation.filter(row=>row.status==="HOLD").length,
   max_drift_pct:reconciliation.some(row=>row.drift_pct===null)?null:Math.max(...reconciliation.map(r=>r.drift_pct))});
 const status=checks.some(c=>!c.ok)?"HOLD":warnings.length?"WARN":"PASS";
 return finish({reconciliation,status,perimeter,floor,deduction,reveals,flush,returns,doors});
}
function schedule(r){
 return [csvFields,...r.reconciliation.map(row=>[row.trade,row.unit,...[row.measured,row.declared,row.difference,row.drift_pct].map(decimal),row.status,r.status])];
}
function draw(d,v,s,r,has){
 const {line,box,text,title,poly,circle,dim,vdim}=d,m=r.metrics,room=s.rooms[0];
 const grey="#c2d0cb",blue="#235d89",wood="#85501c";
 const k=Math.min(310/v.width,285/v.depth),W=k*v.width,H=k*v.depth,X=42+(310-W)/2,Y=80+(285-H)/2;
 const plan=points=>points.map(([x,y])=>[X+x*k,Y+(v.depth-y)*k]);
 title(14,25,"01   PLAN / mm");title(386,25,"02   SCHEDULE");
 dim(X,X+W,Y-15,v.width);vdim(X-15,Y,Y+H,v.depth);
 box(X,Y,W,H,"#f4f7f6",ink,3);
 const door=X+480*k;
 line(door,Y+H,door+k*v.door,Y+H,paper,6);
 line(door,Y+H,door,Y+H-v.door*k,ink,1.4);
 d.path(`M${door} ${Y+H-v.door*k}a${k*v.door} ${k*v.door} 0 0 1 ${k*v.door} ${k*v.door}`,ink,"none",1,dash);
 line(X+W,Y+H-900*k,X+W,Y+H-2100*k,v.verified?blue:bad,6);
 poly([[X+1200*k,Y],[X,Y],[X,Y+1200*k]],has("SHOWER_HEIGHT")?bad:blue,"none",6);
 line(X,Y+1200*k,X+1200*k,Y+1200*k,blue,3);
 line(X+1200*k,Y+1200*k,X+1200*k,Y,blue,1,dash);
 text(X+600*k,Y+620*k,"WET","middle",blue,14,true);
 for(const [paths,color] of [[room.cove_mm,accent],[room.l_box_mm,muted],[room.pelmet_mm,blue]]){
  for(const path of paths)poly(plan(path),color,"none",1.5,"5 4");
 }
 const ends=plan(room.built_ins[0].footprint_mm);
 poly(ends,wood,"#f1e4ce",2);
 for(const j of [0,1])line(...ends[j],...ends[3-j],has("SKIRTING_RETURNS")?bad:wood,4);
 for(const [x,y] of plan(room.electrical_points_mm)){
  circle(x,y,5,paper,ink,1.5);line(x-3,y,x+3,y,ink);line(x,y-3,x,y+3,ink);
 }
 text(X+W/2,Y+H*.57,decimal(r.floor/1e6)+" m²","middle",ink,16,true);
 text(15,396,"⊕  Point    ┄  Ceiling run","start",muted,13);
 text(15,418,"Blue · wet edge / window","start",blue,13);
 text(15,440,"Ochre · cabinet footprint","start",wood,13);
 const xs=[386,595,682,758,824];
 ["Trade","Drawing","Declared","Drift","State"].forEach((t,i)=>text(xs[i],65,t,i?"end":"start",muted,13,true));
 for(const [i,row] of r.reconciliation.entries()){
  const y=96+44*i,col=row.status==="HOLD"?bad:row.status==="WARN"?wood:good;
  line(386,y-20,824,y-20,grey);
  const drift=row.drift_pct===null?"—":fmt(row.drift_pct)+"%";
  [row.trade,decimal(row.measured),decimal(row.declared),drift,row.status].forEach((value,j)=>{
   text(xs[j],y,value,j?"end":"start",j>=3?col:ink,13,j===4);
  });
  text(xs[0],y+15,row.unit,"start",muted,11);
  const ratio=Math.min(1,(row.drift_pct??100)/Math.max(10,v.hold*1.5));
  line(516,y+10,824,y+10,light,4);
  if(ratio)line(516,y+10,516+308*ratio,y+10,col,4);
 }
 line(14,459,824,459,grey);
 text(15,483,"Wall  "+decimal(r.perimeter*v.height/1e6)+" − "+decimal(r.deduction/1e6)+" + "+decimal(r.reveals/1e6)+" m²","start",ink,14,true);
 text(15,507,"Skirting  "+decimal(r.perimeter/1000)+" − "+decimal(r.doors/1000)+" − "+decimal(r.flush/1000)+" + "+decimal(r.returns/1000)+" m","start",ink,14,true);
 text(824,483,"WARN > "+v.warning+"%","end",wood,14,true);
 text(824,507,"HOLD > "+v.hold+"%","end",bad,14,true);
 tableView(schedule(r),"Difference = declared − measured. Drift is the absolute percentage of the measured quantity.");
 return {note:"The wall calculation deducts verified openings and adds the reveals. Skirting deducts the door and wall contact, then adds exposed returns.",
  readings:[["Wall finish",decimal(m.wall_finish_m2)+" m²","VERIFIED_OPENING"],["Membrane",decimal(m.waterproofing_m2)+" m²","SHOWER_HEIGHT","DRY_UPTURN"],
  ["Skirting",decimal(m.skirting_m)+" m","CABINET_SPAN","SKIRTING_RETURNS"],["Peak drift",m.max_drift_pct===null?"N/A":m.max_drift_pct.toFixed(2)+"%","SCHEDULE_DRIFT"]]};
}
