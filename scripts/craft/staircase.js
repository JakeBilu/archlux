const copy={
 heading:"From substrate to finished floor",
 info:"Start from the lower finished floor and add each measured structural rise and change of finish. Raising one substrate changes the rise on either side. The landing adds a final rise with no extra going. Red steps mark failed checks or the extremes of a failed spread.",
 limits:screeningNote+" The radial walkline follows the declared arc. The 1:1 sheet unfolds these arcs in section. Confirm nosing shape, headroom in G40, fixing strength, site clearances and local stair rules independently.",
 register:"Finished tread schedule",
 pass:"The measured levels close. Each rise, going, stride, guard aperture and handrail passes the study limits."
};
const groups=[
 ["Floor build-ups",true,[
  ["lower","Ground tile and screed",30,[0,85,1]],["upper","Upper floor finish",20,[0,85,1]],
  ["finish","Typical tread finish",15,[5,55,1]],["tolerance","Maximum spread",3,[3,5,.1]]
 ]],
 ["Check one tread",true,[
  ["selected","Tread number",4,optionList(Array.from({length:15},(_,i)=>i+1))],
  ["offset","Substrate level change",0,[-20,20,.5]],["patch","Extra finish",0,[0,30,.5]],
  ["open","Open-riser clear gap",0,[0,160,1]],
  ["edge","Nosing profile","rounded",[["rounded","Rounded"],["bevelled","Bevelled"],["flush","Flush"],["sharp","Sharp"],["hooked","Hooked"]]],
  ["contrast","Contrasting strip",true],["slip","Slip-resistant insert",true]
 ]],
 ["Going and winders",false,[
  ["going","Straight going",285,[230,350,1]],["nose","Nosing projection",18,[0,45,1]],
  ["radius","Inside radius",245,[100,450,1]],["angle","Sweep per winder",30,[15,50,.5],"°"],
  ["walk","Walkline from inside",300,[220,550,1]]
 ]],
 ["Guard apertures",false,[
  ["bars","Third baluster bay",92,[30,165,1]],["under","Under the glass",70,[10,160,1]],
  ["post","Glass to end post",36,[5,155,1]],["triangle","Upper triangle throat",140,[70,220,1]]
 ]],
 ["Handrail",false,[
  ["grip","Graspable diameter",42,[20,70,1]],["wall","Minimum wall gap",55,[20,90,1]],
  ["continuous","Continuous through turns",true],["startHeight","Height at start",940,[800,1100,1]],
  ["middleHeight","Height at turn",950,[800,1100,1]],["endHeight","Height at landing",955,[800,1100,1]],
  ["bottom","Lower extension",320,[0,600,1]],["top","Upper extension",320,[0,600,1]]
 ]]
];
const faults={lower:52,upper:35,offset:9,open:106,edge:"hooked",contrast:false,slip:false,nose:31,radius:175,bars:105,
 under:105,post:102,triangle:158,wall:30,continuous:false,top:160};
function measurements(base,v){
 const s=structuredClone(base),i=v.selected-1;
 Object.assign(s,{lower_finish_mm:v.lower,upper_finish_mm:v.upper,tolerance_mm:v.tolerance,walkline_mm:v.walk});
 for(const t of s.treads){
  t.finish_mm=v.finish;t.nosing_mm=v.nose;
  if(t.winder)t.winder={inner_radius_mm:v.radius,angle_deg:v.angle};
  else t.going_mm=v.going;
 }
 s.landing.nosing_mm=v.nose;
 const t=s.treads[i],after=s.treads[i+1]??s.landing;
 t.rough_rise_mm+=v.offset;after.rough_rise_mm-=v.offset;
 Object.assign(t,{finish_mm:v.finish+v.patch,open_gap_mm:v.open,nosing_profile:v.edge,contrasting:v.contrast,slip_resistant:v.slip});
 Object.assign(s.guard,{baluster_gaps_mm:[88,90,v.bars],glass_bottom_gaps_mm:[v.under],glass_post_gaps_mm:[32,v.post],triangle_gaps_mm:[135,v.triangle]});
 Object.assign(s.rail,{diameter_mm:v.grip,min_wall_gap_mm:v.wall,continuous:v.continuous,
  heights_mm:[v.startHeight,v.middleHeight,v.endHeight],bottom_extension_mm:v.bottom,top_extension_mm:v.top});
 return s;
}
function evaluate(s){
 const a=audit(),steps=[],goings=[],tol=s.tolerance_mm;
 let rough=0,previous=0,run=0,winders=0;
 const build=["lower","upper","finish","offset","patch","selected"],runs=["going","radius","angle","walk"];
 [...s.treads,s.landing].forEach((t,i)=>{
  const last=i===s.treads.length,id="S"+pad(i+1),first=a.checks.length;
  const test=(code,ok,value,note,ids)=>a.check(code,ok,value,note,ids,id);
  const finish=last?s.upper_finish_mm:t.finish_mm;
  rough+=t.rough_rise_mm;
  const level=rough+finish-s.lower_finish_mm,rise=level-previous;previous=level;
  test("FINISHED_RISER",between(rise,100,180),mm(rise),"Check each finished rise against 100–180 mm.",build);
  let going=null,narrow=null;
  if(!last){
   if(t.winder){
    const angle=t.winder.angle_deg*(Math.PI/180);
    narrow=t.winder.inner_radius_mm*angle;going=(t.winder.inner_radius_mm+s.walkline_mm)*angle;winders++;
    test("WINDER_NARROW_END",minimum(narrow,100),mm(narrow),"Allow at least 100 mm at the inside arc.",["angle","radius"]);
   }else going=t.going_mm;
   goings.push(going);
   test("WALKLINE_GOING",minimum(going,250),mm(going),"Allow at least 250 mm on the walkline.",runs);
  }
  const stride=2*rise+goings.at(-1);
  test("BLONDEL",between(stride,600,640),mm(stride),"Check 2R + G within 600–640 mm.",[...build,...runs]);
  test("NOSING",t.nosing_mm<=25,mm(t.nosing_mm),"Limit the overhang to 25 mm.",["nose"]);
  const safeEdge=["rounded","bevelled"].includes(t.nosing_profile)||t.nosing_profile==="flush"&&t.nosing_mm===0;
  test("NOSING_PROFILE",safeEdge,t.nosing_profile,"Round or bevel the edge. A flush nose has zero projection.",["edge",...(t.nosing_profile==="flush"?["nose"]:[])]);
  test("CONTRAST",t.contrasting,t.contrasting?"Present":"Missing","Provide a contrasting strip.",["contrast"]);
  test("ANTI_SLIP",t.slip_resistant,t.slip_resistant?"Present":"Missing","Check the slip-resistant insert.",["slip"]);
  test("OPEN_RISER",t.open_gap_mm<100,mm(t.open_gap_mm),"Exclude a 100 mm sphere.",["open"]);
  steps.push({...t,id,x_mm:run,finish_mm:finish,level_mm:level,riser_mm:rise,going_mm:going,narrow_mm:narrow,stride_mm:stride,
   profile:last?"landing":t.winder?"winder":"straight",status:a.checks.slice(first).every(c=>c.ok)?"PASS":"HOLD"});
  run+=going??0;
 });
 const test=(code,ok,value,note,ids=[],where="flight")=>a.check(code,ok,value,note,ids,where);
 test("FLOOR_CLOSURE",Math.abs(rough-s.rough_height_mm)<=1e-7,mm(rough),"Check the measured structural height.");
 if(winders)test("WALKLINE_OFFSET",between(s.walkline_mm,300,Math.min(500,s.width_mm/2)),mm(s.walkline_mm),
  "Keep the walkline 300–500 mm from the inside edge and within the inner half.",["walk"]);
 const rises=steps.map(t=>t.riser_mm),strides=steps.map(t=>t.stride_mm);
 const diff=xs=>Math.max(...xs)-Math.min(...xs);
 for(const [code,key,xs,ids] of [["RISER_SPREAD","riser_mm",rises,build],["GOING_SPREAD","going_mm",goings,runs]]){
  const ok=diff(xs)<=tol+1e-7;
  test(code,ok,mm(diff(xs)),"Hold the full-flight spread within "+tol+" mm.",[...ids,"tolerance"]);
  if(!ok)for(const t of steps)if([Math.min(...xs),Math.max(...xs)].includes(t[key]))t.status="HOLD";
 }
 const gaps={};
 for(const [key,code,field,limit] of [["baluster","BALUSTER_GAP","bars",100],["glass_bottom","GLASS_BOTTOM","under",100],
  ["glass_post","GLASS_POST","post",100],["triangle","TRIANGLE_THROAT","triangle",150]]){
  gaps[key]=Math.max(...s.guard[key+"_gaps_mm"]);
  test(code,gaps[key]<limit,mm(gaps[key]),"Keep the clear opening strictly below "+limit+" mm.",[field],"guard");
 }
 const rail=s.rail,hs=rail.heights_mm;
 test("RAIL_DIAMETER",between(rail.diameter_mm,32,50),mm(rail.diameter_mm),"Use a 32–50 mm grip.",["grip"],"rail");
 test("RAIL_CLEARANCE",rail.min_wall_gap_mm>=40,mm(rail.min_wall_gap_mm),"Allow at least 40 mm clear.",["wall"],"rail");
 test("RAIL_CONTINUITY",rail.continuous,rail.continuous?"Continuous":"Broken","Maintain continuous support.",["continuous"],"rail");
 test("RAIL_HEIGHT",Math.min(...hs)>=900&&Math.max(...hs)<=1000,Math.min(...hs)+"–"+Math.max(...hs)+" mm",
  "Check 900–1,000 mm from pitch line.",["startHeight","middleHeight","endHeight"],"rail");
 for(const side of ["bottom","top"]){
  const length=rail[side+"_extension_mm"];
  test("RAIL_EXTENSION",length>=300,mm(length),"Extend the rail horizontally at least 300 mm.",[side],side);
 }
 Object.assign(a.metrics,{riser_count:steps.length,winder_count:winders,finished_height_mm:previous,run_mm:run,
  first_riser_mm:rises[0],last_riser_mm:rises.at(-1),riser_spread_mm:diff(rises),going_spread_mm:diff(goings),
  stride_min_mm:Math.min(...strides),stride_max_mm:Math.max(...strides),max_open_gap_mm:Math.max(...steps.map(t=>t.open_gap_mm)),
  max_guard_gap_mm:Math.max(gaps.baluster,gaps.glass_bottom,gaps.glass_post),max_triangle_mm:gaps.triangle});
 return siteReceipt(a,{steps,tolerance_mm:tol,rail:{heights_mm:hs,extensions_mm:[rail.bottom_extension_mm,rail.top_extension_mm]},
  guard_gaps_mm:gaps,lower_finish_mm:s.lower_finish_mm,upper_finish_mm:s.upper_finish_mm,walkline_mm:s.walkline_mm});
}
function schedule(r){
 return [csvFields,...r.steps.map(t=>[t.id,t.profile,...[t.rough_rise_mm,t.finish_mm,t.level_mm,t.riser_mm,t.going_mm,
  t.narrow_mm,t.stride_mm,t.nosing_mm,t.open_gap_mm].map(dec),t.nosing_profile,t.contrasting?"yes":"no",t.slip_resistant?"yes":"no",t.status,r.status])];
}

function siteDrawing(r,space){
 const {steps,metrics:m}=r,[bottom,top]=r.rail.extensions_mm,hs=r.rail.heights_mm,lo=hs[0],hi=hs.at(-1);
 const run=m.run_mm,x0=Math.max(420,bottom+120),left=Math.max(2850,x0+run+Math.max(420,top+120));
 const peak=Math.max(0,...steps.map(t=>t.level_mm),steps[0].level_mm+lo,steps.at(-1).level_mm+hi),base=peak+460;
 const foot=base-Math.min(0,...steps.map(t=>t.level_mm-t.finish_mm),-r.lower_finish_mm);
 const width=left+2130,height=Math.max(foot+500,1560+120*steps.length);
 const doc=siteSheet("G56","Finished stair section",r,space,width,height),{line,text}=doc;
 text(90,132,doc.caption,84,doc.color);
 text(90,249,"1:1 mm   /   Developed run "+dec(run)+"   /   Rise "+dec(m.finished_height_mm)+"   /   Walkline "+dec(r.walkline_mm),55,sheetBlue);
 text(left+80,132,"Tread schedule   /   mm",82);
 const cols=[80,395,720,1045,1380,1745];
 ["Step","Rise","Going","Build","2R+G","Check"].forEach((name,i)=>text(left+cols[i],294,name,53,sheetBlue));
 line(left,335,width-80,335,sheetRule,4);
 line(x0-330,base,x0,base,sheetInk,9);line(x0-330,base+r.lower_finish_mm,x0,base+r.lower_finish_mm,sheetBlue,4);
 let previous=base;
 steps.forEach((t,i)=>{
  const x=x0+t.x_mm,y=base-t.level_mm,end=x+(t.going_mm??330);
  const c=t.status!=="PASS"?sheetRed:t.profile==="winder"?sheetBlue:sheetInk;
  const nose=Math.min(t.nosing_mm,end-x),face=x+nose;
  if(nose)line(x,previous,face,previous,c,7);
  line(face,previous,face,y,c,7,`class="riser" data-step="${t.id}"`+(t.open_gap_mm?' stroke-dasharray="10 12"':""));
  line(x,y,end,y,c,8,`class="${t.profile}" data-step="${t.id}"`);
  line(x,y+t.finish_mm,end,y+t.finish_mm,sheetRule,4,'class="substrate"');
  line(x,y,face,y,t.status==="HOLD"?sheetRed:sheetTeal,12,'class="nose"');previous=y;
  [t.id,...[t.riser_mm,t.going_mm,t.finish_mm,t.stride_mm].map(dec),t.status].forEach((value,j)=>text(left+cols[j],438+120*i,value,51,c));
 });
 const a=base-steps[0].level_mm-lo,b=previous-hi;
 line(x0-bottom,a,x0,a,sheetBlue,10);line(x0,a,x0+run,b,sheetBlue,10,'class="rail"');line(x0+run,b,x0+run+top,b,sheetBlue,10);
 const row=570+120*steps.length;
 line(left+80,row-80,width-80,row-80,sheetRule,4);
 text(left+80,row+48,"Full-flight spread   /   mm",69,sheetBlue);
 text(left+80,row+158,"Rise "+dec(m.riser_spread_mm)+"   /   Going "+dec(m.going_spread_mm)+"   /   Limit "+dec(r.tolerance_mm),62);
 text(left+80,row+340,"Largest clear apertures   /   mm",69,sheetBlue);
 text(left+80,row+450,"Guard "+dec(m.max_guard_gap_mm)+"   /   Open rise "+dec(m.max_open_gap_mm)+"   /   Triangle "+dec(m.max_triangle_mm),62);
 text(90,height-280,"Blue treads are winders. Red marks review. Dashed rises are open. Rail joins the end heights.",54);
 text(90,height-132,screeningNote,45);
 return doc.finish();
}
function draw(d,v,s,r,has){
 const {text,title,box,line,circle,path}=d,{steps,metrics:m}=r;
 title(14,26,"01   FINISHED SECTION");text(532,26,"16 RISERS   /   mm","end",muted,13);
 const k=Math.min(426/m.run_mm,300/(m.finished_height_mm+v.endHeight)),x0=66,base=368;
 const X=t=>x0+t.x_mm*k,Y=t=>base-t.level_mm*k,end=x0+m.run_mm*k;
 const first=Y(steps[0]),last=Y(steps.at(-1));
 let previous=base;
 line(x0-43,base,x0,base,ink,3);
 line(x0-43,base+v.lower*k,x0,base+v.lower*k,accent,1.5);
 const railA=first-v.startHeight*k,railB=last-v.endHeight*k;
 const railColor=has("RAIL_HEIGHT","RAIL_EXTENSION","RAIL_CLEARANCE","RAIL_DIAMETER","RAIL_CONTINUITY")?bad:accent;
 line(x0-v.bottom*k,railA,x0,railA,railColor,3);
 line(x0,railA,end,railB,railColor,3,v.continuous?"":"20 10");line(end,railB,end+v.top*k,railB,railColor,3);
 steps.forEach((t,i)=>{
  const x=X(t),y=Y(t),width=(t.going_mm??380)*k,col=t.status==="HOLD"?bad:t.winder?accent:ink;
  const nosing=t.nosing_mm*k,rail=railA+(railB-railA)*t.x_mm/m.run_mm;
  if(!(i%3))line(x+nosing,rail,x+nosing,y,"#8ca6ae",1.2);
  line(x,previous,x+nosing,previous,col,2);line(x+nosing,previous,x+nosing,y,col,2,t.open_gap_mm?"3 3":"");
  box(x,y,width,Math.max(1.5,t.finish_mm*k),t.winder?"#779dcc":"#acc8c3","none");
  line(x,y,x+width,y,col,2.3);line(x,y,x+nosing,y,col,4);
  if(i===v.selected-1)circle(x+width/2,y,5,paper,col,2.5);
  previous=y;
 });
 d.vdim(23,last,base,fmt(m.finished_height_mm)+" rise",muted);
 d.dim(x0,end,405,fmt(m.run_mm)+" developed run",muted);
 const chosen=steps[v.selected-1];
 text(56,70,"LOWER  /  "+dec(m.first_riser_mm)+" mm","start",steps[0].status==="HOLD"?bad:ink,15,true);
 text(56,96,"UPPER  /  "+dec(m.last_riser_mm)+" mm","start",steps.at(-1).status==="HOLD"?bad:ink,15,true);
 text(56,122,"TREAD "+pad(v.selected)+"  /  "+dec(chosen.riser_mm)+" mm","start",chosen.status==="HOLD"?bad:accent,15,true);
 line(550,14,550,410,sheetRule);title(570,26,"02   WINDER PLAN");
 const ox=597,oy=196,sc=139/(v.radius+s.width_mm),inner=v.radius*sc,outer=(v.radius+s.width_mm)*sc;
 const angle=v.angle*Math.PI/180,start=-Math.PI/4-1.5*angle;
 const point=(radius,a)=>[ox+radius*Math.cos(a),oy+radius*Math.sin(a)];
 const arc=(radius,a,b)=>"M"+point(radius,a).join(" ")+"A"+radius+" "+radius+" 0 0 1 "+point(radius,b).join(" ");
 for(let j=0;j<=3;j++)line(...point(inner,start+j*angle),...point(outer,start+j*angle),ink,1.5);
 path(arc(outer,start,start+angle*3),ink,"none",1.6);path(arc(inner,start,start+angle*3),ink,"none",1.6);
 path(arc((v.radius+v.walk)*sc,start,start+angle*3),has("GOING_SPREAD","WALKLINE_OFFSET")?bad:accent,"none",3,"6 3");
 text(819,58,"3 × "+v.angle+"°","end",ink,15,true);
 text(819,83,"R "+v.radius,"end",muted,13);
 const turn=steps[6];
 text(819,223,"Walk "+fmt(turn.going_mm)+" mm","end",turn.status==="HOLD"?bad:ink,14,true);
 text(819,247,"Inner "+fmt(turn.narrow_mm)+" mm","end",has("WINDER_NARROW_END")?bad:ink,13);
 line(570,263,825,263,sheetRule);title(570,288,"03   SPHERE LIMITS");
 [["Guard",m.max_guard_gap_mm,100],["Open rise",m.max_open_gap_mm,100],["Triangle",m.max_triangle_mm,150]].forEach(([label,gap,limit],i)=>{
  const y=325+35*i,c=gap>=limit?bad:good;
  text(571,y,label,"start",ink,14);box(658,y-12,74,12,light,"none");box(658,y-12,74*gap/220,12,c,"none");
  line(658+74*limit/220,y-15,658+74*limit/220,y+3,ink,1.5);text(821,y,gap+" mm","end",c,14,true);
 });
 line(14,425,825,425,sheetRule);title(14,451,"04   RISE DEVIATION");
 text(824,451,"FROM 165 mm   /   TOLERANCE "+v.tolerance+" mm","end",muted,13);
 const dx=792/steps.length,sy=20/Math.max(5,...steps.map(t=>Math.abs(t.riser_mm-165)));
 line(24,484,816,484,muted);
 steps.forEach((t,i)=>{
  const x=24+(i+.5)*dx,delta=t.riser_mm-165,y=484-delta*sy,c=t.status==="HOLD"?bad:accent;
  line(x,484,x,y,c,4);circle(x,y,3.3,c,c);text(x,521,pad(i+1),"middle",i===v.selected-1?accent:muted,12,i===v.selected-1);
 });
 safetyTable(r,"Finished levels use the lower floor as zero. The landing stride uses the final approach going.");
 return {note:"The ring marks the selected tread. The dashed arc is the walkline. Red flags a failed dimension. Export the millimetre section at actual size.",
  readings:[["Rise spread",fmt(m.riser_spread_mm)+" mm","RISER_SPREAD"],["Going spread",fmt(m.going_spread_mm)+" mm","GOING_SPREAD"],
   ["Stride",Math.round(m.stride_min_mm)+"–"+Math.round(m.stride_max_mm),"BLONDEL"],["Guard gap",m.max_guard_gap_mm+" mm","BALUSTER_GAP","GLASS_BOTTOM","GLASS_POST"]]};
}
