const copy={
 heading:"Place the two cameras",
 info:"Drag the A and B handles within their mounting areas or focus a handle and use the arrow keys. Slider tracks also support a single tap. The tinted polygons show lens-height visibility. Dots across the doorway mark three face targets.",
 limits:"This geometric review uses a 16:9 lens estimate, a 1 m wall probe and a 20 × 16 face-height sample grid. Verify the actual lens, masks, night reflections, heat removal and permissions on site. No footage or network connection is used.",
 pass:"The two cameras see one another, cover the doorway and leave the private zone screened. Recorder power and cooling checks pass."
};
const lenses=[[2.8,"2.8 mm · 100°"],[4,"4.0 mm · 80°"]];
const groups=[
 ["Camera A",true,[
   ["ax","A · X",300,[100,3500,25]],["ay","A · Y",300,[100,5500,25]],["az","Yaw A",38,[0,360,1],"°"],
   ["ap","Downward pitch A",30,[0,80,1],"°"],["al","Lens A",2.8,lenses],["high","A on ceiling at 3,150 mm",false]
 ]],
 ["Camera B",true,[
   ["pair","Enable partner camera",true],["bx","B · X",6900,[3700,7100,25]],["by","B · Y",5300,[1650,5500,25]],
   ["bz","Yaw B",218,[0,360,1],"°"],["bp","Downward pitch B",30,[0,80,1],"°"],["bl","Lens B",2.8,lenses]
 ]],
 ["Screening and night mode",true,[
   ["grid","Show face-height dots",true],["partition","Private room partition",true],["blockH","Partition height",3200,[800,3200,50]],
   ["zone","Protected use","bathroom",[["bathroom","Bathroom"],["bed","Bed"]]],
   ["pane","Expose balcony glazing",false],["fan","Swept blade height",2850,[2050,3100,25]],
   ["ir","Infrared night mode",true],["flash","White strobe",false],
   ["animal","Animal zone","pet",[["pet","Pet area"],["aviary","Aviary"]]]
 ]],
 ["PoE and recorder",false,[
   ["room","Recorder location","utility",[["utility","Utility store"],["under_stair","Under stairs"],["tv_console","TV console"]]],
   ["depth","Internal depth",500,[220,630,10]],["height","Internal height",500,[90,600,10]],
   ["vent","Ventilated",true],["flow","Measured air flow",32,[0,60,1],"m³/h"],
   ["load","Heat output",70,[35,150,5],"W"],["budget","PoE budget",60,[10,80,2],"W"]
 ]]
];
const faults={high:true,partition:false,flash:true,bz:355,depth:290,room:"tv_console",vent:false,budget:16};
function measurements(base,v){
 const s=structuredClone(base);
 Object.assign(s.cameras[0],{x_mm:v.ax,y_mm:v.ay,z_mm:v.high?3150:2350,mount:v.high?"ceiling":"wall",
  yaw_deg:v.az,pitch_deg:v.ap,lens_mm:v.al,ir:v.ir,white_strobe:v.flash});
 Object.assign(s.cameras[1],{x_mm:v.bx,y_mm:v.by,yaw_deg:v.bz,pitch_deg:v.bp,lens_mm:v.bl,ir:v.ir,white_strobe:v.flash});
 if(!v.pair){s.cameras.pop();s.pairs=[];}
 if(v.partition)s.occluders[0].top_mm=v.blockH;else s.occluders=[];
 s.zones[0].kind=v.zone;s.zones[1].kind=v.animal;s.fans[0].z_mm=v.fan;
 if(v.pane)s.glass[0].segment_mm=[[4600,3900],[6400,3900]];
 Object.assign(s.nvr,{location:v.room,enclosure_mm:[600,v.depth,v.height],ventilated:v.vent,heat_w:v.load,airflow_m3_h:v.flow,poe_budget_w:v.budget});
 return s;
}
const PI=Math.PI,deg=PI/180,eps=1e-7;
const sub=(a,b)=>[a[0]-b[0],a[1]-b[1]],cross=(a,b)=>a[0]*b[1]-a[1]*b[0],dot=(a,b)=>a[0]*b[0]+a[1]*b[1];
const direction=t=>[Math.cos(t),Math.sin(t)],move=(o,d,r)=>[o[0]+d[0]*r,o[1]+d[1]*r];
const angleOf=d=>Math.atan2(d[1],d[0]),wrap=t=>Math.atan2(Math.sin(t),Math.cos(t));
const sorted=a=>[...a].sort((x,y)=>x-y);
function inside(p,poly){
 let hit=false;
 for(let i=0;i<poly.length;i++){
   const a=poly[i],b=poly[(i+1)%poly.length];
   if(Math.abs(cross(sub(p,a),sub(b,a)))<eps&&p.every((x,k)=>x>=Math.min(a[k],b[k])-eps&&x<=Math.max(a[k],b[k])+eps))return true;
   if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<a[0]+(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1]))hit=!hit;
 }
 return hit;
}
function rayHits(o,d,poly){
 const hits=[];
 for(let i=0;i<(poly.length===2?1:poly.length);i++){
   const a=poly[i],b=poly[(i+1)%poly.length],edge=sub(b,a),v=sub(a,o),den=cross(d,edge);
   if(Math.abs(den)<1e-10){
     if(Math.abs(cross(v,d))<eps)for(const q of [a,b]){const t=dot(sub(q,o),d);if(t>eps)hits.push(t);}
     continue;
   }
   const t=cross(v,edge)/den,u=cross(v,d)/den;
   if(t>eps&&u>=-1e-10&&u<=1+1e-10)hits.push(t);
 }
 return hits.sort((x,y)=>x-y);
}
function spans(o,d,poly,limit){
 const cuts=[0,...rayHits(o,d,poly).filter(t=>t<limit),limit],pairs=[];
 for(let i=1;i<cuts.length;i++){
   const a=cuts[i-1],b=cuts[i];if(b-a>eps&&inside(move(o,d,(a+b)/2),poly))pairs.push([a,b]);
 }
 return pairs;
}
function circleCuts(o,shape,r){
 const pts=[];
 for(let i=0;i<(shape.length===2?1:shape.length);i++){
   const a=shape[i],b=shape[(i+1)%shape.length],v=sub(a,o),e=sub(b,a),aa=dot(e,e),bb=dot(v,e);
   const disc=bb*bb-aa*(dot(v,v)-r*r);
   if(disc>=0)for(const q of [-1,1]){
     const u=(-bb+q*Math.sqrt(disc))/aa;if(u>0&&u<1)pts.push(move(a,e,u));
   }
 }
 return pts;
}
function band(z,bottom,top,a,b){
 const angles=[top,bottom].flatMap(v=>[Math.atan2(z-v,Math.max(eps,a)),Math.atan2(z-v,b)]);
 return [Math.min(...angles),Math.max(...angles)];
}
function lensView(c,s){
 const o=[c.x_mm,c.y_mm],z=c.z_mm,yaw=c.yaw_deg*deg,half=(c.lens_mm===2.8?50:40)*deg;
 const vertical=Math.atan(Math.tan(half)*9/16),lo=c.pitch_deg*deg-vertical,hi=c.pitch_deg*deg+vertical;
 const range=c.range_mm,blocks=s.occluders,room=s.room_mm;
 const planWalls=[room,...blocks.filter(b=>b.base_mm<=z&&b.top_mm>=z).map(b=>b.polygon_mm)];
 const cuts=new Set([-half,half]);
 function directions(set,pts){
   for(const pt of pts){
     const a=wrap(angleOf(sub(pt,o))-yaw);if(Math.abs(a)<half)set.add(a);
   }
 }
 for(const p of [room,...blocks.map(b=>b.polygon_mm)]){
   directions(cuts,p);directions(cuts,circleCuts(o,p,s.clip_probe_mm));
 }
 const stop=t=>Math.min(...planWalls.map(p=>rayHits(o,direction(yaw+t),p)[0]??Infinity));
 const edges=sorted(cuts),angles=new Set(Array.from({length:73},(_,i)=>half*(i/36-1)));
 let blocked=0;
 for(let i=1;i<edges.length;i++)if(stop((edges[i]+edges[i-1])/2)<s.clip_probe_mm)blocked+=edges[i]-edges[i-1];
 for(const a of cuts)for(const delta of [-1e-6,0,1e-6])if(Math.abs(a+delta)<=half)angles.add(a+delta);
 const poly=[o,...sorted(angles).map(a=>move(o,direction(yaw+a),Math.min(range,stop(a))))];
 function sees(pt,h){
   const diff=sub(pt,o),dist=Math.hypot(...diff),alpha=angleOf(diff),pitch=Math.atan2(z-h,dist);
   if(dist<eps||dist>range+eps||Math.abs(wrap(alpha-yaw))>half+1e-10||pitch<lo-1e-10||pitch>hi+1e-10)return false;
   const d=direction(alpha);
   if((rayHits(o,d,room)[0]??Infinity)<dist-eps)return false;
   for(const b of blocks)for(const [a,u] of spans(o,d,b.polygon_mm,dist)){
     const y=z+(h-z)*a/dist,v=z+(h-z)*u/dist;
     if(Math.min(y,v)<=b.top_mm+eps&&Math.max(y,v)>=b.base_mm-eps)return false;
   }
   return true;
 }
 function windowOpen(d,a,b,base,top){
   if(b<a-eps||b<eps)return false;
   const [lower,upper]=band(z,base,top,a,b);
   let windows=[[Math.max(lo,lower),Math.min(hi,upper)]];
   if(windows[0][0]>windows[0][1]+1e-10)return false;
   for(const block of blocks)for(const [x,y] of spans(o,d,block.polygon_mm,a)){
     const [u,v]=band(z,block.base_mm,block.top_mm,x,y),next=[];
     for(const [m,n] of windows){
       if(m<u-1e-10)next.push([m,Math.min(n,u)]);
       if(n>v+1e-10)next.push([Math.max(m,v),n]);
     }
     windows=next;
   }
   return windows.length>0;
 }
 function visible(shape,base,top,radius=0){
   const slices=new Set(cuts),lengths=[range];
   for(const a of [lo,hi])if(Math.abs(a)>eps&&Math.abs(a)<PI/2)for(const h of [base,top]){
     const r=(z-h)/Math.tan(a);if(r>eps&&r<range)lengths.push(r);
   }
   let v;
   if(radius){
     v=sub(shape,o);const dist=Math.hypot(...v),theta=angleOf(v);
     if(dist>0){
       const w=[0,Math.asin(Math.min(1,radius/dist))];
       for(const r of lengths){
         const a=(r*r+dist*dist-radius*radius)/(2*r*dist);
         if(Math.abs(a)<=1)w.push(Math.acos(a));
       }
       for(const delta of w)for(const sign of [-1,1]){
         const a=wrap(theta+sign*delta-yaw);if(Math.abs(a)<=half)slices.add(a);
       }
     }
   }else{
     directions(slices,shape);
     for(const r of lengths)directions(slices,circleCuts(o,shape,r));
   }
   for(let i=0;i<=48;i++)slices.add(half*(i/24-1));
   const cells=sorted(slices);
   for(const a of [...cells.slice(1).map((v,i)=>(v+cells[i])/2),...cells]){
     const d=direction(yaw+a),limit=Math.min(range,rayHits(o,d,room)[0]??range);
     let ranges;
     if(radius){
       const q=dot(d,v),disc=radius*radius-cross(v,d)**2;
       if(disc< -eps)continue;
       const side=Math.sqrt(Math.max(0,disc));ranges=[[Math.max(0,q-side),Math.min(limit,q+side)]];
     }else if(shape.length===2)ranges=rayHits(o,d,shape).filter(r=>r<=limit+eps).map(r=>[r,r]);
     else ranges=spans(o,d,shape,limit);
     for(const [a,b] of ranges)if(windowOpen(d,a,b,base,top))return move(o,d,a);
   }
   return null;
 }
 return {o,z,yaw,half,poly,clip:100*blocked/(2*half),sees,visible};
}

function evaluate(s){
 const {check,checks,metrics:m,finish}=audit(),views=s.cameras.map(c=>lensView(c,s)),n=s.nvr;
 const ids=["A","B"];
 for(const [i,c] of views.entries())check("WALL_CLIP",c.clip<=3+eps,c.clip.toFixed(2)+"%",
   "Keep nearby wall clipping at or below 3% of the horizontal cone.",i?["bx","by","bz"]:["ax","ay","az"],ids[i]);
 const [a,b]=views;
 const ab=b&&a.sees(b.o,b.z),ba=b&&b.sees(a.o,a.z);
 const diagonal=b&&(a.o[0]-3600)*(b.o[0]-3600)<0&&(a.o[1]-2800)*(b.o[1]-2800)<0;
 if(b){
   check("DIAGONAL_PAIR",diagonal,diagonal?"Opposed":"Same side","Place the lenses in opposite plan quadrants.",["ay","by"]);
   check("INTERLOCK",ab&&ba,ab&&ba?"Two ways":ab||ba?"One way":"None",
      "Keep each camera visible to its partner in plan and section.",["ap","bp","az","bz","high"]);
 }
 check("UNPAIRED",Boolean(b),b?"Paired":"Single","Enable a second angle for mutual coverage.",["pair"]);
 const door=s.doorways[0],dir=direction(door.inward_deg*deg);
 const targets=[.15,.5,.85].map(f=>{
   const [a,b]=door.segment_mm,pt=move(a,sub(b,a),f),seen=[];
   for(const [i,c] of views.entries()){
     const v=sub(c.o,pt),dotRatio=dot(v,dir)/Math.max(eps,Math.hypot(...v,c.z-s.face_mm));
     if(dotRatio>=Math.cos(s.max_face_angle_deg*deg)-eps&&c.sees(pt,s.face_mm))seen.push(i);
   }
   return {pt,seen};
 });
 const count=targets.filter(t=>t.seen.length).length;
 check("DOOR_FACE",count===3,count+" / 3 face targets","Aim for a frontal view across the entrance. Overhead views can miss faces.",["pair","bz","by","bp"]);
 const fan=s.fans[0],pane=s.glass[0],hits=[];
 for(const [i,c] of views.entries()){
   const camera=s.cameras[i];
   function inspect(type,tag,point,message,fields){
     check(type,!point,point?"In sight":"Clear",message,fields,ids[i]+" · "+tag);
     if(point)hits.push({i,tag,type,point});
   }
   inspect("FAN_STROBE","fan",c.visible([fan.x_mm,fan.y_mm],fan.z_mm,fan.z_mm,fan.radius_mm),
           "Move the active cone clear of the fan blades.",["high","fan","ap","bp"]);
   if(camera.ir)inspect("IR_GLARE","glass",c.visible(pane.segment_mm,pane.base_mm,pane.top_mm),
           "Screen reflective glass from active night illumination.",["pane","partition","ir"]);
   for(const zone of s.zones){
     const pet=zone.kind==="pet"||zone.kind==="aviary";
     if(pet&&camera.ir&&!camera.white_strobe)continue;
     const point=c.visible(zone.polygon_mm,zone.base_mm,zone.top_mm);
     if(pet)inspect("IR_ONLY",zone.kind,point,"Use infrared only without a white strobe around animals.",["ir","flash"]);
     else inspect("PRIVACY",zone.kind,point,"Keep beds and bathrooms completely outside active sightlines.",["partition","blockH","az","bz"]);
   }
 }
 const volume=v=>v.reduce((a,b)=>a*b,1);
 m.free_volume_l=(volume(n.enclosure_mm)-volume(n.recorder_mm))/1e6;
 const fits=n.enclosure_mm.every((v,i)=>v>n.recorder_mm[i]);
 check("NVR_FIT",fits,fits?"Fits":"Tight","Keep clearance around the recorder.",["depth","height"]);
 check("NVR_VOLUME",minimum(m.free_volume_l,n.min_free_l),fmt(m.free_volume_l)+" L","Reserve at least 35 L of free air space.",["height","depth"]);
 if(n.location==="tv_console")check("SHALLOW_CONSOLE",n.ventilated||n.enclosure_mm[1]>300,mm(n.enclosure_mm[1]),
   "Avoid sealed TV consoles 300 mm deep or less.",["vent","room","depth"]);
 m.required_airflow_m3_h=3600*n.heat_w/(1.2*1005*n.temperature_rise_c);
 const flow=n.ventilated?n.airflow_m3_h:0;
 check("NVR_VENTILATION",minimum(flow,m.required_airflow_m3_h),flow+" m³/h","Verify at least "+fmt(m.required_airflow_m3_h)+" m³/h of cooling air.",["flow","load","vent"]);
 m.poe_load_w=s.cameras.reduce((sum,c)=>sum+c.poe_w,0);
 check("POE_PORTS",n.poe_ports>=views.length,n.poe_ports,"Supply one port per camera.");
 check("POE_BUDGET",minimum(n.poe_budget_w,m.poe_load_w),m.poe_load_w+" W","Allow the peak PoE demand.",["budget"]);
 const grid=[],cells=[0,0,0];
 for(let i=0;i<20;i++)for(let j=0;j<16;j++){
   const p=[(i+.5)*360,(j+.5)*350];
   if(s.occluders.some(b=>b.base_mm<=s.face_mm&&b.top_mm>=s.face_mm&&inside(p,b.polygon_mm)))continue;
   const n=views.filter(c=>c.sees(p,s.face_mm)).length;cells[n]++;grid.push({p,n});
 }
 const total=cells.reduce((a,b)=>a+b);
 m.score_pct=100*checks.filter(c=>c.ok).length/checks.length;m.max_wall_clip_pct=Math.max(...views.map(v=>v.clip));
 m.interlocked_pairs=ab&&ba&&diagonal?1:0;m.face_coverage_pct=100*(cells[1]+cells[2])/total;
 m.overlap_pct=100*cells[2]/total;m.privacy_hits=hits.filter(h=>h.type==="PRIVACY").length;
 return finish({views,targets,hits,ab,ba,diagonal,grid});
}

const planPoint=([x,y])=>[31+x*.068,445-y*.068],cameraColors=["#16598A","#09644E"];
function draw(d,v,s,r,has){
 const {line,box,poly,circle,text,title,arrow}=d,m=r.metrics;
 const goodFill="#D8EFE9",risk="#FBE0D6",floor="#FAFCFA";
 title(13,27,"01   CAMERA PLAN");
 text(523,27,"7,200 × 5,600","end",muted,13);
 line(550,12,550,513,"#c5d1cc");
 const top=planPoint([0,5600])[1];
 box(31,top,7200*.068,5600*.068,floor,ink,1.8);
 const tint=["#368bc32e","#0aa9802e"];
 for(const [i,c] of r.views.entries())poly(c.poly.map(planPoint),cameraColors[i],tint[i],1.1);
 for(const [i,z] of s.zones.entries()){
   const warn=has(i?"IR_ONLY":"PRIVACY");
   poly(z.polygon_mm.map(planPoint),warn?bad:muted,warn?"#ffd1bfaa":i?"#fff5d790":"#f3eeeb",1.1,"5 3");
 }
 if(v.grid)for(const {p,n} of r.grid)circle(...planPoint(p),n?1.35:2.5,n===0?"#b85f35":n===1?"#68929d":"#217064","none");
 for(const wall of s.occluders)poly(wall.polygon_mm.map(planPoint),ink,v.blockH>=2350?"#324c49":"#b7c6c4",1);
 const [p1,p2]=s.glass[0].segment_mm.map(planPoint);
 line(...p1,...p2,has("IR_GLARE")?bad:"#0a7fb7",4);
 const [fx,fy]=planPoint([3600,2800]),radius=.068*s.fans[0].radius_mm,fanCol=has("FAN_STROBE")?bad:"#637470";
 circle(fx,fy,radius,has("FAN_STROBE")?"#ffc3adbb":"#ffffff99",fanCol,1.2).setAttribute("stroke-dasharray",dash);
 for(let i=0;i<3;i++){
   const t=i*2*PI/3-.45;
   const points=[[0,0],[radius*.95,0],[radius*.88,10],[radius*.18,4]].map(([x,y])=>[fx+x*Math.cos(t)-y*Math.sin(t),fy+x*Math.sin(t)+y*Math.cos(t)]);
   poly(points,fanCol,fanCol);
 }
 circle(fx,fy,6,paper,fanCol,2);
 text(fx,fy+79,v.animal.toUpperCase(),"middle",has("IR_ONLY")?bad:ink,13,true);
 text(466,426,v.zone==="bed"?"BED":"BATH","middle",has("PRIVACY")?bad:ink,13,true);
 for(const point of r.targets){
   for(const i of point.seen)line(...planPoint(point.pt),...planPoint(r.views[i].o),cameraColors[i],.8,"2 5");
   circle(...planPoint(point.pt),5,point.seen.length?good:bad,paper,1.4);
 }
 for(const {i,point} of r.hits){
   line(...planPoint(r.views[i].o),...planPoint(point),bad,1.2,"4 3");
   circle(...planPoint(point),4,bad,paper);
 }
 if(v.pair)line(...planPoint(r.views[0].o),...planPoint(r.views[1].o),m.interlocked_pairs?good:bad,1.8,"7 5");
 for(const [i,c] of r.views.entries()){
   const [x,y]=planPoint(c.o),color=cameraColors[i];
   const tip=planPoint(move(c.o,direction(c.yaw),425));
   arrow(x,y,...tip,color);circle(x,y,12,color,paper,1.4);
   text(x,y+4,i?"B":"A","middle",paper,13,true);
 }
 text(272,471,"Door faces · "+r.targets.filter(p=>p.seen.length).length+" / 3","middle",has("DOOR_FACE")?bad:ink,14,true);
 text(272,501,v.grid?"Face grid · orange = missed · green = overlap":"Lenses shown at their mounting height","middle",muted,13);
 title(565,27,"02   INTERLOCK");
 for(const [i,id] of ["A","B"].entries()){
   const c=r.views[i],y=61+53*i;
   circle(581,y,11,cameraColors[i],"none");text(581,y+4,id,"middle",paper,13,true);
   const link=i?r.ba:r.ab;
   text(605,y+4,i?"B → A":"A → B","start",ink,14,true);
   text(823,y+4,link?"VISIBLE":"NO LINK","end",link?good:bad,14,true);
   text(605,y+24,c?Math.round(2*c.half/deg)+"°   clip "+c.clip.toFixed(1)+"%":"Partner disabled","start",c?.clip>3?bad:muted,13);
 }
 line(565,158,823,158,"#c5d1cc");title(565,185,"03   FAN SECTION");
 const A=r.views[0],S=check=>199+(3200-check)*.042;
 const dist=Math.hypot(3600-A.o[0],2800-A.o[1]),q=214/(dist+900);
 const x=580+dist*q,half=Math.min(65,q*720);
 const fanTop=S(v.fan),z=S(A.z);
 line(574,199,821,199,ink,1.7);line(574,S(0),821,S(0),ink,1.7);
 line(x,199,x,fanTop,fanCol,2);line(Math.max(576,x-half),fanTop,Math.min(819,x+half),fanTop,fanCol,4);
 const offset=wrap(angleOf(sub([3600,2800],A.o))-A.yaw),angle=(v.al===2.8?50:40)*deg;
 const aim=Math.abs(offset)<=angle+Math.asin(Math.min(1,720/Math.max(1,dist)));
 const vf=Math.atan(Math.tan(angle)*9/16);
 const ray=t=>{
   if(t>=PI/2)return [581,S(0)];
   const slope=Math.tan(t);
   const run=Math.min(238/q,slope>0?A.z/slope:slope<0?(A.z-3200)/slope:Infinity);
   return [580+q*run,S(A.z-slope*run)];
 };
 if(aim){
   const lo=ray(v.ap*deg-vf),hi=ray(v.ap*deg+vf);
   poly([[580,z],lo,[818,S(0)],hi],"none","#397aa82b");
   for(const point of [lo,hi])line(580,z,...point,cameraColors[0],1.2,dash);
 }
 circle(580,z,5,cameraColors[0],paper);
 text(565,360,"A · "+A.z+" mm","start",cameraColors[0],13);
 text(823,360,"Fan "+v.fan,"end",fanCol,13,true);
 line(565,376,823,376,"#c5d1cc");title(565,400,"04   RECORDER");
 const nvBad=has("NVR_FIT","NVR_VOLUME","SHALLOW_CONSOLE","NVR_VENTILATION");
 box(573,419,81,78,nvBad?risk:goodFill,nvBad?bad:ink);
 box(581,458,65,20,paper,ink);for(const y of [464,470])line(589,y,611,y,muted);
 for(const x of [622,630,638])circle(x,468,2,has("POE_BUDGET")?bad:good,"none");
 if(v.vent)for(const x of [590,614,638])arrow(x,450,x,410,good);
 text(671,437,fmt(m.free_volume_l)+" L free","start",nvBad?bad:ink,13,true);
 text(671,461,(v.vent?v.flow:0)+" / "+fmt(m.required_airflow_m3_h)+" m³/h","start",nvBad?bad:muted,13);
 text(671,487,m.poe_load_w+" / "+v.budget+" W","start",has("POE_BUDGET")?bad:ink,13);
 for(const key of ["bx","by","bz","bp","bl"])$(key).disabled=!v.pair;
 $("blockH").disabled=!v.partition;$("flow").disabled=!v.vent;
 syncHandles();
 return {note:"Plan tints show lens-level visibility. The fan section projects camera A toward the disc. "+(has("FAN_STROBE")?"Blade intersection detected.":"No blade intersection.")+" The score is the share of checks passed.",
   readings:[["G41 score",fmt(m.score_pct)+"%"],["Face coverage",fmt(m.face_coverage_pct)+"%","DOOR_FACE"],
    ["Overlap",fmt(m.overlap_pct)+"%","INTERLOCK","UNPAIRED"],["Privacy hits",m.privacy_hits,"PRIVACY"]]};
}

let syncHandles=()=>{};
function setup(){
 const board=$("board"),handles=[],live=element("div");
 board.style.position="relative";live.className="sr";live.setAttribute("role","status");board.after(live);
 const local=e=>new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
 const position=(x,y)=>planPoint([x.valueAsNumber,y.valueAsNumber]);
 for(const [i,key] of ["a","b"].entries()){
   const x=$(key+"x"),y=$(key+"y"),button=element("button"),name=key.toUpperCase();
   button.id="handle"+name;button.type="button";button.textContent=name;
   button.setAttribute("aria-label",name+" camera. Move with arrow keys, or activate to edit its position.");
   button.style.cssText="position:absolute;transform:translate(-50%,-50%);inline-size:30px;block-size:30px;min-block-size:30px;border-radius:50%;border:2px solid white;color:white;font:700 14px monospace;padding:0;touch-action:none;-webkit-user-select:none;user-select:none;cursor:grab;background:"+cameraColors[i];
   board.append(button);handles.push({button,x,y});
   let pointer=null,dx=0,dy=0,moved=false;
   function set(a,b){
     x.value=Math.round(a/25)*25;y.value=Math.round(b/25)*25;queue();
   }
   function announce(){
     live.textContent="Camera "+name+" moved to the "+(y.valueAsNumber>2800?"upper ":"lower ")+(x.valueAsNumber>3600?"right":"left")+" part of the plan.";
   }
   button.addEventListener("pointerdown",e=>{
     if(!e.isPrimary||e.button!==0)return;
     const p=local(e),[a,b]=position(x,y);dx=p.x-a;dy=p.y-b;
     pointer=e.pointerId;moved=false;button.style.cursor="grabbing";button.setPointerCapture(pointer);
   });
   button.addEventListener("pointermove",e=>{
     if(e.pointerId!==pointer)return;
     const p=local(e);moved=true;
     set((p.x-31-dx)/.068,(445+dy-p.y)/.068);
   });
   button.addEventListener("lostpointercapture",()=>{pointer=null;button.style.cursor="grab";if(moved)announce();});
   button.addEventListener("click",e=>{
     if(moved&&e.detail){moved=false;return;}
     x.closest("details").open=true;x.focus();
   });
   button.addEventListener("keydown",e=>{
     const pair={ArrowUp:[0,1],ArrowDown:[0,-1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
     if(!pair)return;
     e.preventDefault();const step=e.shiftKey?250:25;
     set(x.valueAsNumber+pair[0]*step,y.valueAsNumber+pair[1]*step);announce();
   });
 }
 let frame;
 syncHandles=()=>{
   cancelAnimationFrame(frame);
   frame=requestAnimationFrame(()=>{
     const rect=board.getBoundingClientRect(),matrix=svg.getScreenCTM();
     if(!matrix)return;
     for(const [i,{button,x,y}] of handles.entries()){
       button.hidden=i===1&&!$("pair").checked;
       const p=new DOMPoint(...position(x,y)).matrixTransform(matrix);
       button.style.left=(p.x-rect.left+board.scrollLeft)+"px";
       button.style.top=(p.y-rect.top+board.scrollTop-board.clientTop)+"px";
     }
   });
 };
 new ResizeObserver(syncHandles).observe(svg);
}
