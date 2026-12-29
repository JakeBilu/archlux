const copy={
 heading:"Read a branch from left to right",
 info:"The trap feeds a stack at the right. Each blue mark shows the first vent or air admittance valve (AAV). Downward slopes are positive. The drawing exaggerates each fall separately. The register lists full runs, rodding gaps and spare recess.",
 limits:"Screening only. A licensed plumber and submitting person must verify MS 1402, MS 1228, SPAN and local UBBL requirements, pump curves and backflow protection. Obtain structural approval before any slab chase.",
 register:"Branch register · millimetres",
 pass:"All five branches fit the recess. Trap protection, kitchen service space, tank reserve and pump duty meet the selected checks."
};
const groups=[
 ["Soil branch · WC",true,[
  ["bore","Nominal bore",100,[[75,"75 mm"],[100,"100 mm"],[110,"110 mm"]]],
  ["run","First leg run",2400,[1000,14000,100]],
  ["fall","First leg fall",40,[-20,300,5]],
  ["recess","Available recess",220,[100,480,5]],
  ["chase","Additional slab chase",0,[0,80,5]],
  ["approval","Structural approval recorded",false],
  ["eye","Add rodding eye at midpoint",false]
 ]],
 ["Trap seals and vents",true,[
  ["trap","Second branch","floor_trap",[["floor_trap","Floor trap"],["shower","Shower"]]],
  ["seal","Water seal",75,[30,100,5]],
  ["vacancy","Second branch in an idle room",true],
  ["idle","Basin in an idle room",false],
  ["basinSeal","Basin water seal",50,[25,100,5]],
  ["vent","Basin vent","open",[["open","Open vent"],["aav","Air admittance valve"],["none","Unvented"]]],
  ["station","Basin vent from trap",1400,[200,2200,100]],
  ["waste","40 mm branch","washing",[["washing","Washing machine"],["condensate","Condensate"]]],
  ["indirect","Condensate air gap verified",true]
 ]],
 ["Grease interceptor",false,[
  ["flow","First sink peak",.3,[.1,1,.05],"L/s"],
  ["rated","Rated throughput",.6,[.1,1.5,.05],"L/s"],
  ["retention","Required retention",60,[30,150,5],"s"],
  ["volume","Working volume",35,[10,120,5],"L"],
  ["cabinet","Clear cabinet height",680,[420,880,10]],
  ["basket","Basket removal lift",240,[100,400,10]]
 ]],
 ["Storage and pump duty",false,[
  ["people","Occupants",6,[1,16,1],"people"],
  ["storage","Usable reserve",1200,[300,3000,50],"L"],
  ["supply","Design flow",.6,[.2,1.2,.05],"L/s"],
  ["pipe","Pipe internal diameter",25,[[20,"20 mm"],[25,"25 mm"],[32,"32 mm"],[40,"40 mm"]]],
  ["extra","Fitting equivalent length",12,[0,50,1],"m"],
  ["lift","Static lift",6,[0,18,.5],"m"],
  ["target","Rainshower minimum",1.8,[1,2.5,.1],"bar"],
  ["head","Pump head at flow",32,[10,60,1],"m"],
  ["bypass","Gravity bypass installed",true],
  ["drop","Header above upper outlet",3.5,[0,8,.1],"m"]
 ]]
];
const faults={fall:15,chase:40,recess:135,seal:40,vent:"none",flow:.65,volume:20,cabinet:550,people:12,head:19,drop:.5};
function measurements(base,v){
 const s=structuredClone(base),[wc,floor,basin]=s.branches;
 Object.assign(wc,{diameter_mm:v.bore,outside_mm:v.bore+10,recess_mm:v.recess,chase_mm:v.chase,
  structural_approval:v.approval,cleanouts_mm:v.eye?[0,(v.run+1800)/2]:[0]});
 wc.segments[0]={run_mm:v.run,fall_mm:v.fall};
 Object.assign(floor,{fixture:v.trap,trap_seal_mm:v.seal,idle:v.vacancy});
 s.branches[4].fixture=v.waste;
 if(v.waste==="condensate")s.branches[4].indirect=v.indirect;
 Object.assign(basin,{idle:v.idle,trap_seal_mm:v.basinSeal,vent:v.vent,vent_at_mm:v.vent==="none"?null:v.station});
 Object.assign(s.grease,{fixture_flows_l_s:[v.flow,.2],rated_flow_l_s:v.rated,retention_s:v.retention,
  working_volume_l:v.volume,cabinet_clear_mm:v.cabinet,basket_lift_mm:v.basket});
 Object.assign(s.water,{occupants:v.people,usable_tank_l:v.storage,flow_l_s:v.supply,pipe_id_mm:v.pipe,
  fittings_m:v.extra,static_lift_m:v.lift,rainshower_bar:v.target,pump_head_m:v.head,bypass:v.bypass,bypass_drop_m:v.drop});
 return s;
}
function evaluate(s){
 const {check,checks,metrics:m,finish}=audit(),branches=[];
 for(const [i,b] of s.branches.entries()){
  const [bore,low,high,arm,gap]=branchRules[b.fixture],id="B"+pad(i+1)+" "+b.fixture,first=checks.length;
  check("PIPE_DIAMETER",b.diameter_mm>=bore,mm(b.diameter_mm),"Allow at least "+bore+" mm bore.",["bore"],id);
  if(b.fixture==="condensate")check("INDIRECT_WASTE",b.indirect,b.indirect?"Air gap":"Direct",
    "Verify an indirect condensate discharge with the plumber.",["indirect"],id);
  let run=0,fall=0,deepest=0;
  const profile=[[0,0]];
  for(const [j,segment] of b.segments.entries()){
   const slope=segment.fall_mm/segment.run_mm,tag=id+" / leg "+(j+1);
   const velocity=(b.diameter_mm/4000)**(2/3)*Math.sqrt(Math.max(0,slope))/.011;
   check("MIN_SLOPE",minimum(slope,low),ratio(slope),"Increase fall to at least "+ratio(low)+".",["fall","run"],tag);
   check("MAX_SLOPE",slope<=high+1e-9,ratio(slope),"Reduce fall to "+ratio(high)+" or flatter.",["fall","run"],tag);
   check("SELF_CLEANSING",minimum(velocity,.6),velocity.toFixed(2)+" m/s","Review half-full velocity below 0.6 m/s.",["fall","run","bore"],tag);
   run+=segment.run_mm;fall+=segment.fall_mm;deepest=Math.max(deepest,fall);profile.push([run,fall]);
  }
  const spare=b.recess_mm+(b.structural_approval?b.chase_mm:0)-b.outside_mm-b.cover_mm-deepest;
  check("SLAB_CHASE",!b.chase_mm||b.structural_approval,mm(b.chase_mm),"Obtain structural approval before chasing.",["chase","approval"],id);
  check("RECESS_BUDGET",minimum(spare,0),mm(spare),"Allow cover, outside diameter and the full fall.",["fall","recess","bore"],id);
  const eyes=[...b.cleanouts_mm,run],spacing=Math.max(...eyes.map((x,j)=>x-(eyes[j-1]??0)));
  check("RODDING_ACCESS",b.cleanouts_mm[0]===0,eyes[0]+" mm","Provide branch head access.",["eye"],id);
  check("CLEANOUT_SPACING",spacing<=gap,mm(spacing),"Add access within each "+gap+" mm reach.",["eye","run"],id);
  const required=b.idle||b.fixture==="floor_trap"?75:50,unvented=b.vent_at_mm??run;
  check("TRAP_SEAL",minimum(b.trap_seal_mm,required),mm(b.trap_seal_mm),"Provide a "+required+" mm seal and plan replenishment.",
   i===1?["seal","vacancy"]:["idle","basinSeal"],id);
  check("VENT_DISTANCE",unvented<=arm,mm(unvented),"Place a vent or accepted AAV within "+arm+" mm.",
   i===2?["station","vent"]:["run"],id);
  branches.push({id,bore:b.diameter_mm,run,fall,spare,seal:b.trap_seal_mm,vent:b.vent,unvented,spacing,profile,
   status:checks.slice(first).every(c=>c.ok)?"PASS":"CLASH"});
 }
 const g=s.grease,w=s.water,peak=g.fixture_flows_l_s.reduce((a,b)=>a+b,0),required=peak*g.retention_s;
 const clearance=g.cabinet_clear_mm-g.body_height_mm-Math.max(g.lid_lift_mm,g.basket_lift_mm);
 check("GREASE_FLOW",minimum(g.rated_flow_l_s,peak),peak.toFixed(2)+" L/s","Check rated throughput at peak discharge.",["flow","rated"]);
 check("GREASE_VOLUME",minimum(g.working_volume_l,required),fmt(required)+" L","Provide the required effective volume.",["flow","retention","volume"]);
 check("BASKET_CLEARANCE",minimum(clearance,0),mm(clearance),"Leave room to remove the lid and basket.",["cabinet","basket"]);
 const reserve=w.occupants*w.daily_l_per_person*w.reserve_hours/24,equivalent=w.run_m+w.fittings_m;
 const friction=flow=>10.67*equivalent*(flow/1000)**1.852/(w.hw_c**1.852*(w.pipe_id_mm/1000)**4.87);
 const loss=friction(w.flow_l_s),tdh=w.static_lift_m+loss+Math.max(1.5,w.rainshower_bar)*barHead;
 const residual=(w.pump_head_m-w.static_lift_m-loss)/barHead,gravity=(w.bypass_drop_m-friction(w.bypass_flow_l_s))/barHead;
 check("TANK_RESERVE",minimum(w.usable_tank_l,reserve),reserve+" L","Allow usable reserve for the occupancy.",["people","storage"]);
 check("RAINSHOWER_TARGET",minimum(w.rainshower_bar,1.5),w.rainshower_bar+" bar","Confirm at least 1.5 bar at flow.",["target"]);
 check("PUMP_TDH",minimum(w.pump_head_m,tdh),tdh.toFixed(2)+" m","Check the pump curve at the selected flow.",["head","lift","supply","pipe","extra","target"]);
 check("GRAVITY_BYPASS",w.bypass&&minimum(gravity,w.bypass_min_bar),w.bypass?gravity.toFixed(2)+" bar":"Absent",
  "Verify gravity pressure at the upper outlet.",["bypass","drop"]);
 Object.assign(m,{peak_flow_l_s:peak,retention_volume_l:required,basket_spare_mm:clearance,required_reserve_l:reserve,
  equivalent_length_m:equivalent,friction_m:loss,tdh_m:tdh,residual_bar:residual,bypass_bar:w.bypass?gravity:null,
  branch_count:branches.length,min_recess_spare_mm:Math.min(...branches.map(b=>b.spare))});
 return finish({branches});
}
function schedule(r){
 const f=n=>n.toFixed(3);
 return [["Branch","Bore_mm","Run_mm","Fall_mm","Recess_spare_mm","Seal_mm","Vent","Unvented_mm","Max_rodding_gap_mm","Result","Gate"],
  ...r.branches.map(b=>[b.id,f(b.bore),f(b.run),f(b.fall),f(b.spare),f(b.seal),b.vent,f(b.unvented),f(b.spacing),b.status,r.passed?"PASS":"CLASH"])];
}
function draw(d,v,s,r,has){
 const {line,path,box,text,title,arrow,circle}=d,m=r.metrics,grey="#c1cfca",blue="#186489";
 const a=has("GREASE_VOLUME","GREASE_FLOW","BASKET_CLEARANCE")?bad:good;
 const p=has("PUMP_TDH","RAINSHOWER_TARGET")?bad:good;
 title(14,24,"01   BRANCH FALLS");
 text(824,24,"SCHEMATIC  /  mm","end",muted,13);
 ["Fixture","Run","Fall","Seal","Spare"].forEach((t,i)=>text([15,545,635,725,820][i],53,t,i?"end":"start",muted,13));
 line(14,64,824,64,grey);line(455,48,455,283,blue,5);arrow(455,281,455,293,blue);
 for(const [i,b] of r.branches.entries()){
  const y=82+42*i,c=b.status==="PASS"?good:bad;
  text(15,y+8,b.id.slice(4).toUpperCase().replace("_"," ")+" "+b.bore,"start",c,14,true);
  const scale=14/Math.max(1,...b.profile.map(z=>Math.abs(z[1])));
  const pts=b.profile.map(([x,z])=>[188+267*x/b.run,y+scale*z]);
  path("M159 "+(y-7)+"v12a8 8 0 0 0 16 0v-5h13",c,"none",3);
  line(162,y+5,172,y+5,blue,3);
  d.poly(pts,c,"none",3);
  function station(distance){
   const j=b.profile.findIndex(([x])=>x>=distance),x=188+267*distance/b.run;
   const [x1,y1]=pts[Math.max(0,j-1)],[x2,y2]=pts[j];
   return [x,y2-(x2-x)*(y2-y1)/(x2-x1||1)];
  }
  if(b.vent!=="none"){
   const [x,level]=station(b.unvented);
   line(x,level,x,y-12,blue,2);
   if(b.vent==="aav")line(x-5,y-12,x+5,y-12,blue,3);
   else circle(x,y-12,3,paper,blue,2);
  }
  for(const x of s.branches[i].cleanouts_mm){
   const [pos,level]=station(x);
   box(pos-3,level-3,6,6,paper,c,2);
  }
  [b.run,b.fall,b.seal,b.spare].forEach((q,k)=>text([545,635,725,820][k],y+8,q,"end",c,14));
 }
 line(14,300,824,300,grey);line(407,310,407,512,grey);
 title(14,328,"02   INTERCEPTOR");title(425,328,"03   BOOSTER DUTY");
 const base=490,top=base-.15*v.cabinet,tankTop=base-.15*s.grease.body_height_mm;
 box(21,top,145,base-top,"none",ink,2);box(33,tankTop,121,base-tankTop,"#e1f0f3",a,2);
 line(33,tankTop-3,154,tankTop-3,a,3);
 box(65,tankTop+6,55,30,paper,a,1.5);
 line(65,tankTop+19,120,tankTop+19,a,1,dash);
 arrow(93,tankTop,93,tankTop-v.basket*.15,a);
 line(35,tankTop-v.basket*.15,151,tankTop-v.basket*.15,a,1,dash);
 text(93,510,"Basket lift","middle",muted,12);
 text(188,365,"PEAK / EFFECTIVE","start",muted,13);
 text(188,389,m.peak_flow_l_s.toFixed(2)+" L/s · "+fmt(m.retention_volume_l)+" L","start",a,15,true);
 text(188,433,"REMOVAL SPARE","start",muted,13);
 text(188,457,mm(m.basket_spare_mm),"start",a,18,true);
 const limit=Math.max(m.tdh_m,v.head)*1.08,k=385/limit;
 const marker=426+v.head*k;
 let left=426;
 for(const [w,c] of [[v.lift,"#256484"],[m.friction_m,"#ab641c"],[Math.max(1.5,v.target)*barHead,"#156c57"]]){
  box(left,378,w*k,18,c,"none");left+=w*k;
 }
 line(marker,369,marker,401,ink,2);
 text(426,358,"Head "+v.head+" m","start",p,14,true);
 text(820,358,"Need "+m.tdh_m.toFixed(2)+" m","end",p,14,true);
 text(426,419,"Lift "+v.lift+" + loss "+m.friction_m.toFixed(2)+" + terminal "+(Math.max(1.5,v.target)*barHead).toFixed(2),"start",muted,13);
 text(426,458,"Reserve  "+v.storage+" / "+m.required_reserve_l+" L","start",has("TANK_RESERVE")?bad:ink,15);
 text(426,490,"Gravity  "+(v.bypass?m.bypass_bar.toFixed(2)+" bar":"No bypass"),"start",has("GRAVITY_BYPASS")?bad:ink,15);
 tableView(schedule(r),"Positive fall runs downhill. Spare includes outside diameter and cover.");
 return {note:"Pipe lengths and falls use separate scales. The black marker shows available pump head at design flow.",
  readings:[["Least spare",m.min_recess_spare_mm+" mm","RECESS_BUDGET","SLAB_CHASE"],
   ["Working volume",fmt(m.retention_volume_l)+" L","GREASE_VOLUME","GREASE_FLOW"],
   ["Required TDH",m.tdh_m.toFixed(2)+" m","PUMP_TDH"],["At terminal",m.residual_bar.toFixed(2)+" bar","PUMP_TDH","RAINSHOWER_TARGET"]]};
}
