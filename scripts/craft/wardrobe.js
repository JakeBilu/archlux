const copy={
 heading:"Read the sweep",
 info:"The front and side share the same moving rod. The dashed line tracks the garment hem. Clearance is measured only while the projected envelope overlaps the drawer in plan. Use Sweep once or move the travel slider.",
 limits:"R65 and R55 are project minima. Check the selected laminate grade, grain direction, bend process, fasteners and lift load with the supplier. The geometric sweep assumes a vertical garment envelope.",
 pass:"The simulated rod, garment and arms clear the header, handles and drawer chest throughout the full travel."
};
const groups=[
 ["Garment lift",true,[
  ["travel","Preview travel",64,[0,100,1],"%"],["arm","Arm radius",550,[490,610,5]],
  ["garment","Garment length",1100,[1000,1220,5]],["pivot","Pivot above floor",1600,[1300,1810,5]],
  ["rod","Lift width",900,[540,1200,10]],["angle","Full swing",105,[75,135,1],"°"]
 ]],
 ["Drawers and doors",true,[
  ["chest","Drawer stack top",650,[400,1120,5]],["pull","Handle projection",28,[0,100,1]],
  ["header","Door header drop",110,[80,550,10]],
  ["door","Door system","sliding",[["sliding","Top-hung sliding"],["swing","Swing pair"]]],
  ["aisle","Closed-door aisle",1360,[900,1800,10]]
 ]],
 ["HPL sheets and curves",false,[
  ["corner","Cabinet bend radius",75,[35,145,1]],["toe","Toe-kick radius",55,[30,120,1]],
  ["panel","Flat panel width",1800,[800,2800,10]],["panelHeight","Flat panel height",2400,[1800,3000,10]],
  ["joint","Joint detail","reveal",[["reveal","Shadow groove"],["seam","Butt seam"],["none","Unsplit sheet"]]],
  ["groove","Groove width",6,[2,12,.5]]
 ]],
 ["Bay and services",false,[
  ["bay","Carcass width",1000,[800,1500,10]],["beam","Header beam supported",true],
  ["track","Bottom track fitted",false],["cavity","Rear cavity",35,[0,80,5]],["deduct","Deduct from depth",true],
  ["end","Full-depth visible end",true],["notch","Notch for retained skirting",true]
 ]]
];
const faults={corner:50,toe:42,joint:"none",chest:1000,pull:65,door:"swing",notch:false};
function measurements(base,v){
 const s=structuredClone(base);
 Object.assign(s.cabinet,{width_mm:v.bay,service_mm:v.cavity,carcass_depth_mm:v.deduct?600-v.cavity:600,
  end_panel_depth_mm:v.end?600:565,notch_depth_mm:v.notch?15:0,notch_height_mm:v.notch?95:0});
 s.corner_radius_mm=v.corner;s.toe_radius_mm=v.toe;
 s.panels=[{width_mm:v.panel,height_mm:v.panelHeight,seams_x_mm:v.joint==="none"?[]:[v.panel/2],seams_y_mm:[],
            joint:v.joint,gap_mm:v.joint==="reveal"?v.groove:0}];
 Object.assign(s.doors,{kind:v.door,header_height_mm:v.header,beam_supported:v.beam,bottom_track_mm:v.track?12:0,
                       leaf_mm:v.bay/2+10,clear_opening_mm:v.bay-50});
 s.aisle_mm=v.aisle;
 Object.assign(s.lift,{center_x_mm:v.bay/2,width_mm:v.rod,pivot_z_mm:v.pivot,arm_mm:v.arm,travel_deg:v.angle,garment_mm:v.garment});
 Object.assign(s.drawers,{width_mm:v.bay-100,top_mm:v.chest,handle_projection_mm:v.pull});
 return s;
}
const radians=Math.PI/180;
function evaluate(s){
 const {check,metrics:m,warnings,finish}=audit();
 const b=s.cabinet,l=s.lift,ch=s.drawers,door=s.doors,p=s.panels[0],w=b.width_mm,h=b.height_mm,outer=b.outer_depth_mm;
 const split=p.seams_x_mm.length>0, piece=split?(p.width_mm-p.gap_mm)/2:p.width_mm;
 check("HPL_JOINT",split?(p.joint==="seam"||p.gap_mm===6):p.joint==="none",p.joint+" / "+fmt(p.gap_mm),"Split with a butt seam or a 6 mm shadow groove.",["joint","groove"]);
 check("HPL_SHEET",Math.min(piece,p.height_mm)<=1220&&Math.max(piece,p.height_mm)<=2440,fmt(piece)+" × "+fmt(p.height_mm),"Keep each flat piece within 1,220 × 2,440 mm.",["panel","panelHeight","joint"]);
 check("HPL_CORNER_RADIUS",s.corner_radius_mm>=65,mm(s.corner_radius_mm),"Use at least R65 at cabinet corners.",["corner"]);
 check("HPL_TOE_RADIUS",s.toe_radius_mm>=55,mm(s.toe_radius_mm),"Use at least R55 at toe kicks.",["toe"]);
 m.corner_arc_mm=Math.PI*s.corner_radius_mm/2;m.toe_arc_mm=Math.PI*s.toe_radius_mm/2;m.piece_count=split?2:1;
 m.required_carcass_depth_mm=outer-b.service_mm;
 check("REAR_CAVITY",b.service_mm>=35,mm(b.service_mm),"Keep a 35 mm minimum rear service cavity.",["cavity"]);
 check("CARCASS_DEPTH",Math.abs(b.carcass_depth_mm+b.service_mm-outer)<=.10000001,mm(b.carcass_depth_mm),"Deduct the cavity inside the outer depth.",["deduct"]);
 check("END_PANEL",b.end_panel_depth_mm===outer,mm(b.end_panel_depth_mm),"Return the end to the rear wall.",["end"]);
 check("SKIRTING_DEPTH",b.notch_depth_mm>=b.skirting_depth_mm,mm(b.notch_depth_mm),"Clear the skirting depth.",["notch"]);
 check("SKIRTING_HEIGHT",b.notch_height_mm>=b.skirting_height_mm,mm(b.notch_height_mm),"Clear the skirting height.",["notch"]);
 if(door.kind==="sliding"){
   check("HEADER_SUPPORT",door.beam_supported,door.beam_supported?"Supported":"Unverified","Verify support behind the sliding header.",["beam"]);
   check("BOTTOM_TRACK",!door.bottom_track_mm,mm(door.bottom_track_mm),"Keep the threshold track-free.",["track"]);
 }
 check("LIFT_WIDTH",between(l.width_mm,560,1150),mm(l.width_mm),"Check lift width against 560–1,150 mm.",["rod"]);
 check("LIFT_ARM",between(l.arm_mm,520,580),mm(l.arm_mm),"Check the 520–580 mm arm range.",["arm"]);
 check("GARMENT_LENGTH",between(l.garment_mm,1050,1150),mm(l.garment_mm),"Check the 1,050–1,150 mm hang.",["garment"]);
 check("HANDLE_DOOR",ch.front_mm+ch.handle_projection_mm<=outer,mm(ch.front_mm+ch.handle_projection_mm),"Keep interior handles behind the closed door.",["pull"]);
 const obstacles=[["header",0,outer-door.header_depth_mm,h-door.header_height_mm,w,outer,h]];
 const pitch=(ch.top_mm-ch.bottom_mm)/3;
 for(let i=0;i<3;i++){
   const z=ch.bottom_mm+i*pitch,top=z+pitch,handle=top-Math.min(15,pitch/4);
   obstacles.push(["drawer",ch.x_mm,b.service_mm,z,w-ch.x_mm,ch.front_mm,top]);
   if(ch.handle_projection_mm)obstacles.push(["handle",w/2-100,ch.front_mm,handle-Math.min(20,pitch/2),w/2+100,ch.front_mm+ch.handle_projection_mm,handle]);
 }
 const end=l.travel_deg*radians,R=l.arm_mm,py=l.pivot_y_mm,pz=l.pivot_z_mm,left=(w-l.width_mm)/2,right=w-left;
 const components=[["garment",left,right,50,l.garment_mm,0,false],["rod",left,right,12,12,12,false],
  ["left arm",left-8,left+8,8,8,8,true],["right arm",right-8,right+8,8,8,8,true]];
 const hits=[],gaps=[];
 // Sweep the centre against each expanded obstacle. Extrema, corner
 // bearings and circle/edge contacts bound all possible changes of state.
 for(const [kind,x0,y0,z0,x1,y1,z1] of obstacles)for(const [part,a,bx,depth,below,above,arm] of components){
   if(bx<x0||a>x1)continue;
   const yMin=y0-py-depth, yMax=y1-py+depth,zMin=z0-pz-above,zMax=z1-pz+below;
   const angles=[0,end,Math.PI/2];
   for(const y of [yMin,yMax]) {
     if(Math.abs(y)<=R){const t=Math.asin(y/R);angles.push(t,Math.PI-t);}
     for(const z of [zMin,zMax])angles.push(Math.atan2(y,z));
   }
   for(const z of [zMin,zMax])if(Math.abs(z)<=R)angles.push(Math.acos(z/R));
   const events=angles.filter(t=>t>=0&&t<=end).sort((a,b)=>a-b);
   const intersects=t=>{
     let lo=arm?0:R,hi=R;
     for(const [start,stop,direction] of [[yMin,yMax,Math.sin(t)],[zMin,zMax,Math.cos(t)]]) {
       if(Math.abs(direction)<1e-12){if(start>1e-8||stop< -1e-8)return false;continue;}
       lo=Math.max(lo,Math.min(start/direction,stop/direction));hi=Math.min(hi,Math.max(start/direction,stop/direction));
     }
     return lo<=hi+1e-8;
   };
   if(part==="garment"&&kind==="drawer") {
     const overlap=events.filter(t=>R*Math.sin(t)>=yMin-1e-8&&R*Math.sin(t)<=yMax+1e-8);
     if(overlap.length)gaps.push(pz+R*Math.cos(overlap.at(-1))-l.garment_mm-z1);
   }
   const first=events.find(intersects);
   if(first!==undefined)hits.push({kind,part,angle:first/radians});
 }
 m.drawer_gap_mm=gaps.length?Math.min(...gaps):null;m.min_hem_mm=pz+R*Math.cos(end)-l.garment_mm;
 m.collision_count=hits.length;
 check("LIFT_BAY",door.clear_opening_mm>=l.width_mm+16,mm(door.clear_opening_mm),"Clear both arms through the parked doors.",["bay","rod"]);
 check("LIFT_PIVOT",py-50>=b.service_mm&&py+50<=outer,mm(py),"Stow the garment inside the carcass.",["cavity"]);
 check("LIFT_HEAD",h>=pz+R+12,mm(h-pz-R-12),"Leave room above the stowed rod.",["pivot","arm"]);
 check("HEM_FLOOR",minimum(m.min_hem_mm,0),mm(m.min_hem_mm),"Keep the hem above the floor.",["pivot","garment","angle"]);
 for(const kind of ["header","handle","drawer","shelf"]){
   const contacts=hits.filter(c=>c.kind===kind);
   check("LIFT_"+kind.toUpperCase(),!contacts.length,contacts.length+" contacts","Clear the "+kind+" through the full lift sweep.",
     [kind==="header"?"header":kind==="handle"?"pull":"chest","pivot"]);
 }
 m.door_clear_mm=s.aisle_mm-(door.kind==="swing"?door.leaf_mm:0);
 m.lift_clear_mm=s.aisle_mm-Math.max(0,py+R*Math.sin(Math.min(end,Math.PI/2))+50-outer);
 m.clear_aisle_mm=Math.min(m.door_clear_mm,m.lift_clear_mm);
 check("DRESSING_AISLE",minimum(m.clear_aisle_mm,s.min_aisle_mm),mm(m.clear_aisle_mm),"Keep 900 mm clear during use.",["door","aisle"]);
 if(between(m.clear_aisle_mm,900,999.999))warnings.push("Review the preferred 1,000 mm dressing clearance.");
 return finish({hits,obstacles,piece});
}
function draw(d,v,s,r,has){
 const {title,line,box,circle,path,poly,text,dim,vdim}=d,m=r.metrics,l=s.lift,b=s.cabinet;
 const H=2400,below=Math.max(0,-m.min_hem_mm),k=Math.min(.143,350/(H+below)),floor=435-below*k,top=floor-H*k,w=b.width_mm;
 const fx=x=>152+(x-w/2)*k,Y=z=>floor-z*k,X=y=>341+y*k;
 const hit=type=>r.hits.some(t=>t.kind===type);
 const angle=v.travel*v.angle/100,position=t=>[l.pivot_y_mm+v.arm*Math.sin(t*radians),v.pivot+v.arm*Math.cos(t*radians)];
 const [rodY,rodZ]=position(angle), hem=rodZ-v.garment;
 const rodColor=has("LIFT_BAY","LIFT_WIDTH","LIFT_HEAD","LIFT_ARM")?bad:accent;
 const cloth=r.hits.length?"#f1c2b1":"#cbded7",clothEdge=r.hits.length?bad:"#36665d";
 title(14,28,"01   ELEVATION");title(309,28,"02   LIFT SWEEP");title(602,28,"03   SHEET + BENDS");
 for(const x of [291,583])line(x,12,x,512,"#c9d4d1");
 // Front opening and three equal drawers.
 const x0=fx(0),x1=fx(w),f=fx(50);
 box(x0,top,w*k,H*k,"#ede4d5");box(x0+4,top+4,w*k-8,H*k-8,"#f9f8f3");
 const header=has("HEADER_SUPPORT","LIFT_HEADER")?bad:ink;
 box(x0,top,w*k,k*v.header,header===bad?"#f5d5c8":"#decebb",header,1.5);
 dim(x0,x1,top-18,fmt(w));
 vdim(x0-14,top,floor,"2400.0");
 const pitch=(v.chest-80)/3;
 for(let i=0;i<3;i++){
   const y=Y(v.chest-i*pitch);
   box(f,y,(w-100)*k,pitch*k,hit("drawer")?"#ffd8cb":"#ede0cd",hit("drawer")?bad:ink);
   if(v.pull)box(152-100*k,y+2,200*k,3,hit("handle")?bad:ink,"none");
 }
 const end=v.rod*k/2;
 for(const side of [-1,1])line(152+side*end,Y(v.pivot),152+side*end,Y(rodZ),rodColor,3);
 line(152-end,Y(rodZ),152+end,Y(rodZ),rodColor,4);
 // Garment silhouettes show the current drop. The checked envelope covers
 // the full rod even when the illustration has space between hangers.
 const n=5,shift=v.rod*k/n;
 for(let i=0;i<n;i++){
   const mid=152-end+shift*(i+.5),y=Y(rodZ),u=shift*.45,z=Y(hem);
   path("M"+mid+" "+y+"q4 -6 5 0l-5 7",ink);
   poly([[mid-2,y+6],[mid-u,y+14],[mid-u,y+35],[mid-u*.78,y+32],[mid-u*.78,z],
         [mid+u*.78,z],[mid+u*.78,y+32],[mid+u,y+35],[mid+u,y+14],[mid+2,y+6],[mid,y+12]],
      clothEdge,i%2?cloth:"#eff1e5",1);
   line(mid,y+12,mid,z-3,clothEdge,.65);
 }
 line(x0-10,floor,x1+10,floor,ink,1.6);text(151,462,"Lift "+mm(v.rod),"middle",rodColor,14,true);
 text(151,493,"3 drawers · "+fmt(v.chest),"middle",hit("drawer")?bad:muted,13);
 // Side cut, actual obstructing volumes and the vertical garment envelope.
 const outer=X(600);
 box(X(0),top,k*600,Y(0)-top,"#f8f9f6");
 box(X(0),top,v.cavity*k,H*k,has("REAR_CAVITY","CARCASS_DEPTH")?"#eaac98":"#cfdcd7","none");
 box(X(v.cavity),top,3,H*k,"#d4b894",ink);
 line(outer,top,outer,floor,ink,1,dash);
 const ht=Y(rodZ);
 for(const [kind,,y0,z0,,y1,z1] of r.obstacles){
   const col=hit(kind)?bad:kind==="header"?header:ink;
   box(X(y0),Y(z1),(y1-y0)*k,(z1-z0)*k,col===bad?"#f7bcaa":kind==="handle"?"#56685f":"#d9c4a8",col);
 }
 const panelX=X(0);
 path("M"+panelX+" "+floor+"h6v-15h-6",v.notch?ink:bad,v.notch?"#b7c2b9":"#f3a38f");
 if(v.door==="swing")line(outer,Y(35),X(600+s.doors.leaf_mm),Y(35),accent,2,dash);
 else if(v.track)box(outer-4,floor-4,8,4,bad,bad);
 const arc=Array.from({length:81},(_,i)=>position(v.angle*i/80)), pivot=[X(l.pivot_y_mm),Y(v.pivot)];
 poly([pivot,...arc.map(([y,z])=>[X(y),Y(z)]),pivot],"none","#e6dfca87");
 poly(arc.map(([y,z])=>[X(y),Y(z)]),accent,"none",2.2,dash);
 poly(arc.map(([y,z])=>[X(y),Y(z-v.garment)]),clothEdge,"none",2,dash);
 line(...pivot,X(rodY),ht,rodColor,4);circle(...pivot,4,ink,paper,1.5);
 const gx=X(rodY);
 box(gx-50*k,ht,100*k,k*v.garment,cloth,clothEdge,1.4);
 circle(gx,ht,4,rodColor,paper);
 for(const contact of r.hits) {
   const [y,z]=position(contact.angle),x=X(y),cy=Y(z-(contact.part==="garment"&&contact.kind!=="header"?v.garment:0));
   circle(x,cy,5,bad,paper,1.4);
 }
 dim(X(0),outer,top-18,"600.0");
 const leg=Y(hem);
 line(gx+10,leg,548,leg,clothEdge,1,dash);
 vdim(553,ht,leg,fmt(v.garment),clothEdge);
 line(317,floor,565,floor,ink,1.6);
 text(437,462,fmt(angle)+"° · hem "+mm(hem),"middle",clothEdge,14,true);
 text(437,493,"Chest gap "+mm(m.drawer_gap_mm),"middle",hit("drawer")?bad:muted,13);
 // HPL flat layout and developed quarter turns.
 const unit=Math.min(188/v.panel,166/v.panelHeight),pw=unit*v.panel,ph=unit*v.panelHeight;
 const px=710-pw/2,py=88+(166-ph)/2,sheet=has("HPL_SHEET","HPL_JOINT")?bad:ink;
 dim(px,px+pw,66,fmt(v.panel),sheet);vdim(px-11,py,py+ph,fmt(v.panelHeight),sheet);
 box(px,py,pw,ph,sheet===bad?"#fbe6dd":"#eedec7",sheet,1.5);
 for(let x=px+6;x<px+pw-2;x+=9)path("M"+x+" "+(py+1)+"q-3 38 0 "+(ph-2),"#b3a188","none",.65);
 if(v.joint!=="none"){
   line(710,py,710,py+ph,sheet,v.joint==="reveal"?Math.max(2,v.groove*unit):1.4,v.joint==="seam"?dash:"");
 }
 text(710,275,m.piece_count+" × "+mm(r.piece),"middle",sheet,14,true);
 line(596,292,827,292,"#cad5d3");
 function corner(x,z,radius,limit,tag){
   const rr=radius*.44,color=radius<limit?bad:accent;
   path("M"+x+" "+(z+76)+"V"+(z+rr)+"a"+rr+" "+rr+" 0 0 1 "+rr+" "+(-rr)+"H"+(x+79),color,"none",6);
   const center=[x+rr,z+rr];
   line(...center,center[0]-rr/Math.SQRT2,center[1]-rr/Math.SQRT2,color,1.4);
   circle(...center,2.4,color,"none");
   text(x+39,z+99,"R"+radius,"middle",color,15,true);
   text(x+39,z+119,tag,"middle",muted,12);
 }
 corner(612,321,v.corner,65,"CABINET");corner(728,321,v.toe,55,"TOE KICK");
 text(710,476,"90° arc "+mm(m.corner_arc_mm),"middle",muted,13);
 text(710,500,"Min R65  /  R55","middle",ink,13);
 $("groove").disabled=v.joint!=="reveal";$("beam").disabled=$("track").disabled=v.door!=="sliding";
 const first=r.hits.toSorted((a,b)=>a.angle-b.angle)[0];
 return {note:first?"First contact at "+fmt(first.angle)+"° · "+first.part+" against "+first.kind+". The audit checks the entire sweep.":
   "Dashed arcs track the rod and hem through "+v.angle+"°. The lowest hem is "+mm(m.min_hem_mm)+" above the floor.",
   readings:[["Lift contacts",m.collision_count,"LIFT_HEADER","LIFT_DRAWER","LIFT_HANDLE"],["Drawer gap",mm(m.drawer_gap_mm),"LIFT_DRAWER"],
    ["Clear aisle",mm(m.clear_aisle_mm),"DRESSING_AISLE"],["HPL pieces",m.piece_count,"HPL_SHEET","HPL_JOINT"]]};
}
function setup(){
 const button=element("button");button.type="button";button.id="play";button.textContent="Sweep once";
 $("zoom").before(button);
 let animation=0;
 function stop(){cancelAnimationFrame(animation);animation=0;button.textContent="Sweep once";}
 function start(){
   if(animation){stop();return;}
   const time=performance.now();button.textContent="Stop sweep";
   function tick(t){
     const k=Math.min(1,(t-time)/3400);
     $("travel").value=Math.round(50-50*Math.cos(k*2*Math.PI)); refresh();
     if(k<1)animation=requestAnimationFrame(tick);else stop();
   }
   animation=requestAnimationFrame(tick);
 }
 button.addEventListener("click",start);
 for(const el of [form,$("reset"),$("stress")])el.addEventListener(el===form?"input":"click",stop);
 document.addEventListener("visibilitychange",()=>{if(document.hidden)stop();});
}
