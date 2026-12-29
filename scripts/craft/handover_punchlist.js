const copy={
 heading:"Follow each pin to verification",
 info:"Every defect retains its measured location. Move pin 02 beside pin 01 to see the callouts separate. Rectified items still need verification. A failed retest holds the register even if the item is marked closed.",
 limits:screeningNote+" This is a DLP inspection record for the declared scope. Retain signed survey and test evidence separately. Only a competent electrical person should supply RCD records. The chosen trip times are project screens.",
 register:"Physical closeout register",
 pass:"All five items are verified. The recorded inspections meet the selected limits."
};
const states=[["open","Open"],["rectified","Rectified"],["verified_closed","Verified closed"]];
const ranks=[["critical","Critical"],["major","Major"],["cosmetic","Cosmetic"]];
const groups=[
 ["01 · Waterproofing",true,[
  ["hours","Recorded duration",48,[0,72,1],"h"],["water","Residual depth",1,[0,8,.1]],
  ["moisture","Soffit moisture change",0,[-5,15,.1],"%"],
  ["state1","Verification · 01","verified_closed",states]
 ]],
 ["02 · Tile tap test",true,[
  ["zone","Tile exposure","shower_floor",[["standard","Standard floor"],["traffic_corner","High-traffic corner"],["shower_floor","Shower floor"]]],
  ["hollow","Hollow area per tile",0,[0,25,.1],"%"],["state2","Verification · 02","verified_closed",states],
  ["x","Pin 02 from left",1320,[0,2800,1]],["y","Pin 02 from top",1430,[0,2600,1]]
 ]],
 ["03 · Door reveals",false,[
  ["step","Face step",.8,[-5,5,.1]],["skew","Reveal skew",1,[-5,5,.1]],
  ["state3","Verification · 03","verified_closed",states]
 ]],
 ["04 · Electrical record",false,[
  ["rated","Trip time at 1× IΔn",32,[0,300,1],"ms"],["fast","Trip time at 5× IΔn",18,[0,100,1],"ms"],
  ["tripped","Both trips recorded",true],["state4","Verification · 04","verified_closed",states]
 ]],
 ["05 · Wall finish",false,[
  ["rank","Severity · 05","cosmetic",ranks],["state5","Verification · 05","verified_closed",states]
 ]],
 ["Project limits",false,[
  ["hold","Ponding duration",24,optionList([24,48]," h")],["depth","Maximum residual",2,[2,3,.1]],
  ["limit","Maximum trip time",40,[30,40,1],"ms"]
 ]]
];
const faults={hours:12,water:4.6,moisture:2,state1:"rectified",hollow:3,state2:"open",x:1190,y:1380,
 step:2.2,skew:-2,state3:"rectified",rated:75,fast:44,state5:"open"};
function measurements(base,v){
 const s=structuredClone(base),[pond,tile,join,rcd,paint]=s.pins;
 s.limits={ponding_hours:v.hold,pond_depth_mm:v.depth,trip_ms:v.limit};
 s.pins.forEach(p=>p.status=v["state"+p.id]);
 pond.test={duration_hours:v.hours,residual_pond_depth_mm:v.water,soffit_moisture_delta_pct:v.moisture};
 tile.x_mm=v.x;tile.y_mm=v.y;tile.test={zone:v.zone,hollow_area_pct_per_tile:v.hollow};
 join.test={step_mm:v.step,skew_mm:v.skew};
 rcd.test={trip_1x_ms:v.tripped?v.rated:null,trip_5x_ms:v.tripped?v.fast:null};
 paint.severity=v.rank;
 return s;
}
// Space for labels is independent of the survey coordinates. The export
// uses fixed millimetre distances. The preview uses larger screen markers.
function placePins(rooms,pins,rad,pitch,preview=false){
 const boxes=rooms.map(r=>r.bounds_mm);
 const width=Math.max(...boxes.map(b=>b[0]+b[2])),height=Math.max(...boxes.map(b=>b[1]+b[3]));
 const placed=[];
 function* positions(x,y,[a,b,w,h]){
  for(let ring=0;ring<=4;ring++)for(let j=-ring;j<=ring;j++)for(let i=-ring;i<=ring;i++){
   if(Math.max(Math.abs(i),Math.abs(j))!==ring)continue;
   const u=x+i*pitch,v=y+j*pitch;
   if(u>=a+rad&&u<=a+w-rad&&v>=b+rad&&v<=b+h-rad)yield [u,v];
  }
  for(let i=0;;i++)yield [width+pitch,120+pitch*i];
 }
 for(const p of pins){
  const {x_mm:x,y_mm:y}=p;
  for(const [u,v] of positions(x,y,rooms.find(r=>r.id===p.room).bounds_mm)){
   if(placed.some(([a,b])=>Math.hypot(u-a,v-b)<pitch))continue;
   if(boxes.some(([a,b])=>preview?(u>a-260&&u<a+1250&&v>b-260&&v<b+750):
     (u>a-100&&u<a+320&&v>b-100&&v<b+250)))continue;
   if(pins.some(q=>(q.x_mm!==x||q.y_mm!==y)&&Math.hypot(u-q.x_mm,v-q.y_mm)<rad+20))continue;
   p.label_mm=[u,v];placed.push([u,v]);break;
  }
 }
 return [Math.max(width,...placed.map(p=>p[0]+rad)),Math.max(height,...placed.map(p=>p[1]+rad))];
}
function evaluate(s){
 const a=audit(),pins=[],limits=s.limits;
 const rooms=s.rooms.map((room,i)=>({...room,id:"R"+pad(i+1)}));
 for(const p of s.pins.slice().sort((a,b)=>a.id-b.id)){
  const tag="P"+pad(p.id),start=a.checks.length,t=p.test;
  const test=(code,ok,value,note,ids)=>a.check(code,ok,value,note,ids,tag);
  if(p.trade==="waterproofing"){
   test("POND_DURATION",t.duration_hours>=limits.ponding_hours,t.duration_hours+" h","Confirm the full hold time.",["hours","hold"]);
   test("POND_DEPTH",t.residual_pond_depth_mm<=limits.pond_depth_mm,mm(t.residual_pond_depth_mm),"Investigate residual water.",["water","depth"]);
   test("SOFFIT_CHANGE",t.soffit_moisture_delta_pct===0,t.soffit_moisture_delta_pct+"%","Require zero moisture change.",["moisture"]);
  }else if(p.trade==="tiling"){
   const maximum=t.zone==="standard"?5:0;
   test("TILE_HOLLOW",t.hollow_area_pct_per_tile<=maximum,t.hollow_area_pct_per_tile+"%","Allow at most "+maximum+"% per tile in this zone.",["hollow","zone"]);
  }else if(p.trade==="joinery"){
   for(const [id,code] of [["step","REVEAL_STEP"],["skew","REVEAL_SKEW"]]){
    const value=t[id+"_mm"];test(code,Math.abs(value)<=1.5,mm(value),"Keep absolute deviation within 1.5 mm.",[id]);
   }
  }else if(p.trade==="electrical"){
   for(const [x,v,id] of [[1,t.trip_1x_ms,"rated"],[5,t.trip_5x_ms,"fast"]]){
    test("RCD_"+x+"X",v!==null&&v>0&&v<=limits.trip_ms,v===null?"No record":v+" ms",
     "Confirm "+x+"× trip time with the competent electrical person.",[id,"tripped","limit"]);
   }
  }
  const retest=t?(a.checks.slice(start).every(c=>c.ok)?"pass":"fail"):"visual";
  const closed=p.status==="verified_closed",serious=p.severity!=="cosmetic";
  test("VERIFIED_CLOSURE",closed||!serious,p.status.replaceAll("_"," "),"Require independent verification of major and critical items.",["state"+p.id,...(p.id===5?["rank"]:[])]);
  if(!serious&&!closed)a.warnings.push(tag+" · Keep the cosmetic item on the closeout register.");
  pins.push({...p,retest,readings:t??{},result:retest==="fail"||serious&&!closed?"HOLD":closed?"PASS":"WARN"});
 }
 const count=key=>pins.filter(p=>p.severity===key&&p.result!=="PASS").length,verified=pins.filter(p=>p.result==="PASS").length;
 Object.assign(a.metrics,{pin_count:pins.length,verified_count:verified,closure_pct:100*verified/pins.length,
  critical_pending:count("critical"),major_pending:count("major"),cosmetic_pending:count("cosmetic"),
  failed_retests:pins.filter(p=>p.retest==="fail").length,blocking_count:pins.filter(p=>p.result==="HOLD").length});
 return siteReceipt(a,{rooms,pins,limits,extent_mm:placePins(rooms,pins,pinRadius,pinPitch)});
}
function schedule(r){
 return [csvFields,...r.pins.map(p=>[p.id,p.room,dec(p.x_mm),dec(p.y_mm),p.trade,p.severity,p.status,
  ...measures.map(k=>k in p.readings?(k==="zone"?p.readings[k]:dec(p.readings[k])):""),p.retest,p.result,r.status])];
}
function siteDrawing(r,space){
 const {pins,rooms,metrics:m}=r,[w,h]=r.extent_mm,left=Math.max(1500,w+300),width=left+3900;
 const keyY=940+pins.length*155,evidenceY=keyY+rooms.length*120+160;
 const height=Math.max(970+h,evidenceY+pins.length*145+520);
 const doc=siteSheet("G57","Handover closeout",r,space,width,height),{text,box,circle,line}=doc;
 text(120,200,doc.caption,110,doc.color);
 text(120,402,"1:1 mm   /   "+m.verified_count+" of "+pins.length+" verified   /   "+m.blocking_count+" blocking   /   "+m.failed_retests+" failed or missing retests",76,sheetBlue);
 for(const room of rooms){
  const [x,y,a,b]=room.bounds_mm;
  box(120+x,590+y,a,b,"none",sheetInk,12,`class="room" data-room="${room.id}"`);
  text(160+x,698+y,room.id,83,sheetBlue);
 }
 for(const p of pins){
  const x=p.x_mm+120,y=p.y_mm+590,[a,b]=p.label_mm;
  if(a!==p.x_mm||b!==p.y_mm)line(x,y,120+a,590+b,sheetInk,6,'class="leader"');
  circle(x,y,15,sheetInk,sheetInk,1,`class="anchor" data-id="${p.id}"`);
 }
 const cols=[80,380,810,1720,2440,3380];
 ["Pin","Room","Trade","Severity","Status","Review"].forEach((name,i)=>text(left+cols[i],675,name,82,sheetBlue));
 line(left+80,731,width-110,731,sheetRule,5);
 pins.forEach((p,i)=>{
  const [a,b]=p.label_mm,c=p.result==="PASS"?sheetTeal:p.result==="HOLD"?sheetRed:"#915306";
  circle(120+a,590+b,pinRadius,c,"#FFFFFF",5,`class="pin" data-id="${p.id}"`);
  text(120+a,611+b,p.id,62,"#FFFFFF","middle",'class="pin-label"');
  ["id","room","trade","severity","status","result"].forEach((key,j)=>text(left+cols[j],852+155*i,String(p[key]).replaceAll("_"," "),86,c));
 });
 rooms.forEach((room,i)=>text(left+80,keyY+i*120,room.id+"   /   "+room.kind,78));
 line(left+80,evidenceY-145,width-110,evidenceY-145,sheetRule,5);
 text(left+80,evidenceY,"Retest evidence",96,sheetBlue);
 pins.forEach((p,i)=>{
  const y=evidenceY+190+145*i,t=p.readings;
  let evidence="Visual inspection";
  if(p.retest==="missing")evidence="Awaiting retest";
  else if(p.trade==="waterproofing")evidence=dec(t.duration_hours)+" h   /   Residual "+dec(t.residual_pond_depth_mm)+" mm   /   Soffit "+dec(t.soffit_moisture_delta_pct)+"%";
  else if(p.trade==="tiling")evidence=t.zone.replaceAll("_"," ")+"   /   Hollow "+dec(t.hollow_area_pct_per_tile)+"%";
  else if(p.trade==="joinery")evidence="Step "+dec(t.step_mm)+" mm   /   Skew "+dec(t.skew_mm)+" mm";
  else if(p.trade==="electrical")evidence="1× "+dec(t.trip_1x_ms)+" ms   /   5× "+dec(t.trip_5x_ms)+" ms";
  text(left+80,y,p.id,85);text(left+380,y,evidence,82);
  text(left+3380,y,p.retest,82,["missing","fail"].includes(p.retest)?sheetRed:sheetTeal);
 });
 text(120,height-145,screeningNote,58);
 return doc.finish();
}

function draw(d,v,s,r,has){
 const {text,title,line,box,circle}=d,m=r.metrics,k=.0615,left=24,top=68;
 const X=x=>left+x*k,Y=y=>top+y*k;
 const pins=r.pins.map(p=>({...p}));
 placePins(r.rooms,pins,240,570,true);
 const color=p=>p.result==="PASS"?good:p.result==="HOLD"?bad:"#915306";
 title(14,26,"01   DEFECT PLAN");text(466,26,"7,200 × 4,500 mm","end",muted,13);
 d.dim(X(0),X(2800),59,"2,800",muted,-5);d.dim(X(2800),X(7200),59,"4,400",muted,-5);
 for(const room of r.rooms){
  const [x,y,w,h]=room.bounds_mm;
  box(X(x),Y(y),w*k,h*k,room.id==="R01"?"#e7f1ef":room.id==="R02"?"#f3f0eb":"#f4f6f8",ink,2);
  text(X(x)+10,Y(y)+22,room.id,"start",muted,14,true);
 }
 for(const p of pins){
  const x=X(p.x_mm),y=Y(p.y_mm),[a,b]=p.label_mm;
  line(x,y,X(a),Y(b),ink,1.2);circle(x,y,2.5,ink,ink);
 }
 for(const p of pins){
  const [u,v]=p.label_mm;
  circle(X(u),Y(v),14.5,color(p),paper,2);text(X(u),Y(v)+5,p.id,"middle",paper,15,true);
 }
 text(24,371,"R01 Bath   /   R02 Entry   /   R03 Living","start",muted,13);
 line(488,13,488,379,sheetRule);
 title(506,26,"02   CLOSEOUT");text(824,26,m.verified_count+" / "+m.pin_count,"end",ink,15,true);
 pins.forEach((p,i)=>{
  const y=62+i*65,c=color(p);
  text(506,y,pad(p.id),"start",c,14,true);
  text(538,y,p.trade[0].toUpperCase()+p.trade.slice(1),"start",ink,15,true);
  text(823,y,p.result,"end",c,14,true);
  text(538,y+22,p.severity+" · "+p.status.replaceAll("_"," "),"start",muted,13);
  if(i<4)line(505,y+36,824,y+36,sheetRule);
 });
 line(14,393,824,393,sheetRule);title(14,422,"03   RETEST EVIDENCE");
 text(823,422,"LIMITS  /  "+v.hold+" h  ·  "+v.depth+" mm  ·  "+v.limit+" ms","end",muted,13);
 const entries=[
  ["Ponding",v.hours+" h  /  "+v.water+" mm","Soffit "+v.moisture+"%"],
  ["Hollow tile",v.hollow+"% per tile",v.zone.replaceAll("_"," ")],
  ["Step / skew",v.step+"  /  "+v.skew+" mm","Limit ±1.5 mm"],
  ["RCD 1× / 5×",v.tripped?v.rated+"  /  "+v.fast+" ms":"Missing","Recorded test"]
 ];
 entries.forEach(([label,value,ref],i)=>{
  const x=16+207*i,c=pins[i].retest==="fail"?bad:good;
  if(i)line(x-10,439,x-10,513,sheetRule);
  text(x,455,label,"start",muted,13);text(x,483,value,"start",c,16,true);text(x,509,ref,"start",ink,13);
 });
 safetyTable(r,"Each row retains the original coordinates and recorded measurements. A blank test cell is outside that inspection.");
 return {note:"Leader lines connect numbered callouts to measured points. Green means verified, amber needs follow-up and red holds handover. The 1:1 export uses millimetres.",
  readings:[["Verified",m.closure_pct+"%"],["Blocking",m.blocking_count,"VERIFIED_CLOSURE"],["Retest failures",m.failed_retests],
   ["Cosmetic open",m.cosmetic_pending]]};
}
