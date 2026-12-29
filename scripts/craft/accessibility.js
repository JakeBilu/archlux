const copy={
 heading:"Check a transfer before issue",
 info:"The 1,500 mm circle is tested at the marked centre against each finished wall, fixture, folded seat and door sweep. The register also includes the bedroom and corridor. Check the full route and actual user transfer separately.",
 limits:screeningNote+" MS 1184 and ISO 21542 inform the review. The product class, installed wet pendulum reading and wet barefoot evidence are separate checks. Confirm fixings, actual reach and rescue access on site.",
 register:"Room and ramp clearances",
 pass:"All three turning locations, the entry, shower support, wet finish and ramp pass the selected screen."
};
const groups=[
 ["Bathroom entry",true,[
  ["clear","Clear opening",900,[700,1100,1]],
  ["opening","Door movement","out",[["out","Outward"],["sliding","Sliding"],["in","Inward"]]],
  ["release","Outside emergency release",true],["lip","Threshold rise",8,[0,55,1]],
  ["bevel","Bevelled transition",true],["existing","Existing entry · 20 mm limit",false]
 ]],
 ["Turning location",true,[
  ["centreX","Centre from left",1400,[450,2500,1]],["centreY","Centre from entry",1320,[400,2200,1]],
  ["vanity","Basin left edge",2300,[1400,2400,1]],["folded","Folded seat projection",95,[25,300,1]]
 ]],
 ["Seat and controls",false,[
  ["height","Seat height",465,[350,600,1]],["depth","Usable depth",430,[300,600,1]],
  ["seatBack","Seat backing verified",true],["handheld","Handheld shower",true],
  ["holder","Handset above floor",980,[600,1400,1]],["mixer","Mixer above floor",940,[600,1400,1]]
 ]],
 ["Grab bars",false,[
  ["form","Grip arrangement","L",[["L","L-shaped"],["pair","Horizontal and vertical"],["horizontal","Horizontal only"],["vertical","Vertical only"],["none","Missing"]]],
  ["barBack","Bar backing verified",true],["grip","Grip diameter",40,[20,65,1]],
  ["knuckle","Clear gap to wall",55,[15,100,1]],["horizontal","Horizontal height",780,[550,1050,1]],
  ["length","Horizontal length",700,[250,1100,1]],["low","Vertical bottom",750,[500,1100,1]],
  ["high","Vertical top",1350,[1150,1550,1]]
 ]],
 ["Wet surface",false,[
  ["ptv","Wet pendulum",42,[10,75,1],"PTV"],["rating","Product class","R11",optionList(floorClasses)],
  ["bare","Wet barefoot suitability verified",true]
 ]],
 ["Ramp and landings",false,[
  ["rise","Vertical rise",150,[50,300,1]],["run","Horizontal run",1950,[1000,4500,1]],
  ["width","Clear ramp width",1300,[800,1800,1]],["bottom","Bottom landing",1300,[700,1900,1]],
  ["top","Top landing",1500,[700,1900,1]],["level","Both landings level",true],
  ["kerb","Kerb on both edges",100,[0,180,1]]
 ]]
];
const faults={clear:790,opening:"in",release:false,lip:38,bevel:false,centreX:1960,folded:240,height:530,
 depth:365,seatBack:false,mixer:1280,grip:54,knuckle:30,ptv:27,rating:"R9",run:1300,top:960,kerb:50};
function measurements(base,v){
 const s=structuredClone(base),r=s.rooms[0],q=r.shower;
 r.turn_mm=[v.centreX,v.centreY];r.fixtures_mm[0][0]=v.vanity;
 Object.assign(r.door,{clear_mm:v.clear,opening:v.opening,emergency_release:v.release,threshold_mm:v.lip,bevelled:v.bevel,existing:v.existing});
 Object.assign(q,{height_mm:v.height,depth_mm:v.depth,folded_mm:v.folded,backed:v.seatBack,handheld:v.handheld,holder_mm:v.holder,mixer_mm:v.mixer});
 Object.assign(q.bars,{form:v.form,backed:v.barBack,diameter_mm:v.grip,wall_gap_mm:v.knuckle,horizontal_height_mm:v.horizontal,
   horizontal_length_mm:v.length,vertical_bottom_mm:v.low,vertical_top_mm:v.high});
 Object.assign(r.floor,{wet_ptv:v.ptv,rating:v.rating,barefoot_verified:v.bare});
 Object.assign(s.ramp,{rise_mm:v.rise,run_mm:v.run,width_mm:v.width,top_landing_mm:v.top,bottom_landing_mm:v.bottom,
   top_level:v.level,bottom_level:v.level,left_kerb_mm:v.kerb,right_kerb_mm:v.kerb});
 return s;
}
function evaluate(s){
 const a=audit(),rooms=[];
 const overlap=([x,y,w,h],[u,v,b,d])=>x<u+b&&u<x+w&&y<v+d&&v<y+h;
 s.rooms.forEach((r,i)=>{
  const id="R"+pad(i+1),first=a.checks.length,[x,y]=r.turn_mm,w=r.width_mm,h=r.depth_mm;
  const f=r.door,c=f.clear_mm,o=f.offset_mm,q=r.shower,floor=r.floor;
  const test=(code,ok,value,note,ids=[])=>a.check(code,ok,value,note,i?[]:ids,id);
  test("DOOR_CLEAR",c>=850,mm(c),"Measure 850 mm clear or more.",["clear"]);
  const narrow=c>=850&&c<900;
  if(narrow)a.warnings.push(id+" · Aim for a preferred 900 mm clear doorway.");
  if(r.kind==="bathroom"){
   test("RESCUE_OPENING",f.opening!=="in",f.opening,"Open out or slide for rescue access.",["opening"]);
   test("EMERGENCY_RELEASE",f.emergency_release,f.emergency_release?"Present":"Absent","Provide release from outside.",["release"]);
  }
  const lipLimit=f.existing?20:12;
  test("THRESHOLD",f.threshold_mm<=lipLimit&&(!f.threshold_mm||f.bevelled),mm(f.threshold_mm),"Use flush or bevel up to "+lipLimit+" mm.",["lip","bevel","existing"]);
  const fixtures=r.fixtures_mm,obstacles=fixtures.slice();
  let seat=null;
  if(floor){
   test("WET_PTV",floor.wet_ptv>=36,floor.wet_ptv+" PTV","Confirm wet PTV of at least 36.",["ptv"]);
   test("WET_CLASS",floorClasses.indexOf(floor.rating)>=(q?2:1),floor.rating,"Check the R11 shower product screen.",["rating"]);
   test("BAREFOOT",floor.barefoot_verified,floor.barefoot_verified?"Verified":"Review","Check barefoot use independently.",["bare"]);
   test("SHOWER_SEAT",Boolean(q),q?"Present":"Missing","Provide a transfer seat.");
  }
  if(q){
   const y0=q.seat_y_mm-q.width_mm/2,d=q.depth_mm,fold=q.folded_mm,b=q.bars;
   const footprint=[w-d,y0,d,q.width_mm];
   const fits=y0>=0&&y0+q.width_mm<=h&&d<=w&&fold>0&&fold<=d&&!fixtures.some(p=>overlap(footprint,p));
   seat=[w-fold,y0,fold,q.width_mm];obstacles.push(seat);
   test("SEAT_FIT",fits,mm(d),"Leave room to lower the seat.",["depth","folded"]);
   test("SEAT_HEIGHT",between(q.height_mm,450,480),mm(q.height_mm),"Set 450–480 mm above floor.",["height"]);
   test("SEAT_DEPTH",q.depth_mm>=400,mm(q.depth_mm),"Allow 400 mm usable depth.",["depth"]);
   test("FOLDED_PROJECTION",between(fold,1,150),mm(fold),"Limit folded projection to 150 mm.",["folded"]);
   test("SEAT_BACKING",q.backed,q.backed?"Verified":"Missing","Verify load-bearing support.",["seatBack"]);
   test("HANDHELD",q.handheld,q.handheld?"Present":"Missing","Provide a handheld shower.",["handheld"]);
   for(const [code,k] of [["HOLDER_REACH","holder"],["MIXER_REACH","mixer"]]){
    const value=q[k+"_mm"];
    test(code,between(value,800,1100),mm(value),"Locate the control within 800–1,100 mm above floor.",[k]);
   }
   test("GRAB_FORM",["L","pair"].includes(b.form),b.form,"Provide horizontal and vertical grips.",["form"]);
   test("GRAB_BACKING",b.backed,b.backed?"Verified":"Missing","Verify all grab-bar anchors.",["barBack"]);
   for(const [code,value,lo,hi,key] of [["GRAB_DIAMETER",b.diameter_mm,35,45,"grip"],
      ["KNUCKLE_CLEARANCE",b.wall_gap_mm,50,75,"knuckle"],["GRAB_HEIGHT",b.horizontal_height_mm,700,850,"horizontal"]]){
    test(code,between(value,lo,hi),mm(value),"Review the "+lo+"–"+hi+" mm mounting range.",[key]);
   }
   test("GRAB_LENGTH",b.horizontal_length_mm>=600,mm(b.horizontal_length_mm),"Provide a 600 mm horizontal grip.",["length"]);
   test("VERTICAL_GRIP",b.vertical_bottom_mm<=b.horizontal_height_mm&&b.vertical_top_mm>=1200,
    b.vertical_bottom_mm+"–"+b.vertical_top_mm+" mm","Connect the transfer zone with a grip to 1,200 mm.",["low","high","horizontal"]);
  }
  let radius=Math.min(x,w-x,y,h-y,...obstacles.map(([u,v,b,d])=>Math.hypot(Math.max(u-x,x-u-b,0),Math.max(v-y,y-v-d,0))));
  if(f.opening==="in")radius=Math.min(radius,x>=o?Math.max(0,Math.hypot(x-o,y)-c):Math.hypot(o-x,Math.max(y-c,0)));
  const entry=h>=900&&!obstacles.some(p=>overlap([o,0,c,900],p));
  test("ENTRY_ZONE",entry,entry?"Clear":"Blocked","Clear the first 900 mm inside the door.",["clear","vanity"]);
  test("TURN_CIRCLE",minimum(2*radius,1500),mm(2*radius),"Clear the entire 1,500 mm turning circle.",["centreX","centreY","vanity","folded","opening"]);
  const status=a.checks.slice(first).some(c=>!c.ok)?"HOLD":narrow?"WARN":"PASS";
  rooms.push({...r,id,offset_mm:o,clear_mm:c,threshold_mm:f.threshold_mm,wet_ptv:floor?.wet_ptv??null,rating:floor?.rating??null,
    seat_mm:seat,turn_diameter_mm:2*radius,margin_mm:radius-750,status});
 });
 const p=s.ramp,ratioValue=p.run_mm/p.rise_mm,rampStart=a.checks.length;
 a.check("RAMP_GRADE",minimum(ratioValue,12),"1:"+dec(ratioValue),"Set the ramp at 1:12 or gentler.",["rise","run"],"ramp");
 a.check("RAMP_WIDTH",p.width_mm>=1200,mm(p.width_mm),"Allow 1,200 mm clear width.",["width"],"ramp");
 for(const end of ["bottom","top"]){
  const level=p[end+"_level"],len=p[end+"_landing_mm"];
  a.check("LANDING_LENGTH",len>=1200,mm(len),"Provide a 1,200 mm landing.",[end],end);
  a.check("LEVEL_LANDING",level,level?"Level":"Sloped","Keep both landings level.",["level"],end);
 }
 for(const side of ["left","right"]){
  const h=p[side+"_kerb_mm"];
  a.check("EDGE_KERB",h>=100,mm(h),"Protect both edges to 100 mm.",["kerb"],side);
 }
 Object.assign(a.metrics,{room_count:rooms.length,minimum_turn_mm:Math.min(...rooms.map(r=>r.turn_diameter_mm)),
  minimum_door_mm:Math.min(...rooms.map(r=>r.clear_mm)),ramp_ratio:ratioValue,wet_ptv:rooms[0].wet_ptv});
 return siteReceipt(a,{rooms,ramp:{...p,status:a.checks.slice(rampStart).every(c=>c.ok)?"PASS":"HOLD"}});
}
function schedule(r){
 const rows=[csvFields,...r.rooms.map(s=>[s.id,s.kind,...[s.turn_diameter_mm,s.margin_mm,s.clear_mm,s.threshold_mm].map(dec),
  s.door.opening,...[s.seat_mm?.[2],s.shower?.height_mm,s.shower?.holder_mm,s.shower?.mixer_mm,s.shower?.bars.diameter_mm,
  s.wet_ptv].map(dec),s.rating??"N/A",...Array(9).fill(""),s.status,r.status])];
 const p=r.ramp;
 rows.push(["A01","ramp",...Array(12).fill(""),...[p.rise_mm,p.run_mm,p.width_mm,p.bottom_landing_mm,p.top_landing_mm,
  p.left_kerb_mm,p.right_kerb_mm].map(dec),p.bottom_level?"yes":"no",p.top_level?"yes":"no",p.status,r.status]);
 return rows;
}

function siteDrawing(r,space){
 const doc=siteSheet("G55","Accessible spaces",r,space,1000,160+285*r.rooms.length,false);
 const {line,box,circle,text}=doc;
 text(24,37,doc.caption,22,doc.color);text(976,37,"Ramp   1:"+dec(r.metrics.ramp_ratio),18,sheetBlue,"end");
 r.rooms.forEach((s,i)=>{
  const top=65+285*i,w=s.width_mm,h=s.depth_mm,[cx,cy]=s.turn_mm;
  const x1=Math.min(0,cx-750),y1=Math.min(0,cy-750),x2=Math.max(w,cx+750),y2=Math.max(h,cy+750);
  const k=Math.min(420/(x2-x1),235/(y2-y1)),a=240-(x1+x2)*k/2,b=top+143-(y1+y2)*k/2;
  line(24,top,976,top,sheetRule);
  box(a,b,w*k,h*k,"#f2f6f5");
  for(const [x,y,u,v] of s.fixtures_mm)box(a+x*k,b+y*k,u*k,v*k,"#d3dcd9");
  if(s.seat_mm){const [x,y,u,v]=s.seat_mm;box(a+x*k,b+y*k,u*k,v*k,sheetBlue);}
  line(a+s.offset_mm*k,b,a+(s.offset_mm+s.clear_mm)*k,b,sheetBlue,5);
  const [x,y]=s.turn_mm,color=s.margin_mm>=0?sheetTeal:sheetRed;
  circle(a+x*k,b+y*k,750*k,"none",color,2,'class="turn" data-diameter-mm="1500"');
  text(495,top+55,s.id+"   ·   "+s.kind+"   /   "+s.status,20);
  text(495,top+97,"Available turning diameter   "+dec(s.turn_diameter_mm)+" mm",17,color);
  text(495,top+138,"Door   "+dec(s.clear_mm)+" mm   /   "+s.door.opening+"   /   Lip   "+dec(s.threshold_mm)+" mm");
  if(s.rating)text(495,top+179,"Wet PTV   "+dec(s.wet_ptv)+"   /   Product   "+s.rating);
  const t=s.shower;
  text(495,top+222,t?"Seat "+dec(t.height_mm)+"   /   Holder "+dec(t.holder_mm)+"   /   Mixer "+dec(t.mixer_mm)+"   /   Grip Ø"+dec(t.bars.diameter_mm)+" mm":
   "Circle   1,500 mm   /   Blue   clear opening",14,sheetBlue);
 });
 text(24,130+285*r.rooms.length,screeningNote,13);
 return doc.finish();
}
function draw(d,v,s,r,has){
 const {text,title,box,circle,line,arrow}=d,bath=r.rooms[0],m=r.metrics;
 const k=.114,left=43,top=67,right=left+3000*k,base=top+2600*k,X=x=>left+k*x,Y=y=>top+k*y;
 const turn=has("TURN_CIRCLE")?bad:good,door=has("DOOR_CLEAR","RESCUE_OPENING","EMERGENCY_RELEASE","THRESHOLD")?bad:accent;
 title(14,26,"01   BATHROOM PLAN");text(413,26,"3,000 × 2,600 mm","end",muted,13);
 text(43,53,v.clear+" mm  /  "+({in:"inward",out:"outward",sliding:"sliding"})[v.opening],"start",door,14,true);
 box(left,top,3000*k,2600*k,"#f5f8f7",ink,2);
 box(X(450),top,v.clear*k,900*k,"#e6eef2","none");
 for(const [x,y,w,h] of bath.fixtures_mm)box(X(x),Y(y),w*k,h*k,"#c7d5d2",ink,1.3);
 box(right-v.depth*k,Y(1330),v.depth*k,500*k,"#efeee9",muted,1,{"stroke-dasharray":"4 3"});
 box(right-v.folded*k,Y(1330),v.folded*k,500*k,has("FOLDED_PROJECTION")?bad:accent,ink);
 line(X(450),top,X(450+v.clear),top,door,5);
 if(v.opening==="in"){
  d.path("M"+X(450)+" "+top+"h"+v.clear*k+"a"+v.clear*k+" "+v.clear*k+" 0 0 1 "+(-v.clear*k)+" "+v.clear*k+"Z",bad,"#ffe0d5",1.4);
 }else if(v.opening==="sliding")arrow(X(475),top+14,X(450+v.clear)-5,top+14,door);
 else arrow(X(450+v.clear/2),top+29,X(450+v.clear/2),top+6,door);
 const cx=X(v.centreX),cy=Y(v.centreY);
 circle(cx,cy,750*k,turn===bad?"#bd381a12":"#05775c10",turn,2.4);
 line(cx-9,cy,cx+9,cy,turn);line(cx,cy-9,cx,cy+9,turn);
 line(cx-750*k,cy,cx+750*k,cy,turn,1,"4 4");
 text(43,389,"Ø1,500","start",turn,15,true);text(385,389,"Radial margin "+fmt(bath.margin_mm)+" mm","end",turn,14,true);
 line(432,13,432,405,sheetRule);
 title(453,26,"02   SEATED REACH");text(822,26,"ABOVE FLOOR","end",muted,13);
 const zz=h=>356-.18*h;
 box(463,zz(1100),348,300*.18,"#dcece7","none");
 for(const h of [800,1100]){
  line(463,zz(h),811,zz(h),accent,1,"4 3");
  text(820,zz(h)+(h===1100?-7:16),String(h),"end",muted,12);
 }
 line(470,63,470,356,ink,3);line(460,356,819,356,ink,2);
 const rail=has("GRAB_FORM","GRAB_BACKING","GRAB_LENGTH","GRAB_HEIGHT","GRAB_DIAMETER","KNUCKLE_CLEARANCE","VERTICAL_GRIP")?bad:accent;
 if(["L","horizontal","pair"].includes(v.form))line(485,zz(v.horizontal),485+.16*v.length,zz(v.horizontal),rail,.18*v.grip);
 if(["L","vertical","pair"].includes(v.form))line(485+.16*v.length+(v.form==="pair"?12:0),zz(v.low),485+.16*v.length+(v.form==="pair"?12:0),zz(v.high),rail,.18*v.grip);
 const seatColor=has("SEAT_HEIGHT","SEAT_DEPTH","SEAT_BACKING")?bad:ink;
 box(470,zz(v.height),v.depth*.18,8,seatColor,seatColor);
 line(475,zz(v.height)+48,470+v.depth*.15,zz(v.height)+8,seatColor,3);
 text(485,zz(v.height)-11,"Seat "+v.height,"start",seatColor,13,true);
 circle(716,zz(v.mixer),8,paper,has("MIXER_REACH")?bad:ink,3);
 line(748,zz(v.holder)+16,760,zz(v.holder),has("HOLDER_REACH","HANDHELD")?bad:ink,5);
 circle(762,zz(v.holder),7,paper,has("HOLDER_REACH","HANDHELD")?bad:ink,3);
 text(707,72,"MIXER","middle",muted,12);text(788,72,"HANDSET","middle",muted,12);
 text(470,389,"Reach band 800–1,100 mm","start",accent,14,true);text(820,389,"Ø"+v.grip+" grip","end",rail,14,true);
 line(14,407,825,407,sheetRule);title(14,434,"03   RAMP");
 const factor=742/(v.bottom+v.run+v.top),a=44+v.bottom*factor,b=a+v.run*factor;
 const end=495-v.rise*factor,c=has("RAMP_GRADE","RAMP_WIDTH","LANDING_LENGTH","LEVEL_LANDING","EDGE_KERB")?bad:good;
 line(44,495,a,495,ink,3);line(a,495,b,end,c,4);line(b,end,786,end,ink,3);
 text(824,434,"1:"+fmt(m.ramp_ratio)+"   /   kerb "+v.kerb+" mm","end",c,15,true);
 text((44+a)/2,516,v.bottom+" mm","middle",ink,13);
 text((a+b)/2,516,v.run+" run","middle",c,13,true);text((b+786)/2,516,v.top+" mm","middle",ink,13);
 safetyTable(r,"Available turning diameter at the selected centre. Margin is radial.");
 return {note:"The circle marks the full turn. Blue marks the entry and folded seat. The dashed seat outline shows the deployed depth. The green band shows seated reach.",
  readings:[["Bath turn",Math.round(bath.turn_diameter_mm)+" mm","TURN_CIRCLE"],["Door",v.clear+" mm","DOOR_CLEAR","RESCUE_OPENING"],
   ["Wet surface",v.ptv+" PTV","WET_PTV","WET_CLASS","BAREFOOT"],["Ramp","1:"+fmt(m.ramp_ratio),"RAMP_GRADE","LANDING_LENGTH"]]};
}
