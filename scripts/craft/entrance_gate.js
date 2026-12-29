const copy={
 heading:"Follow the critical pose",
 info:"Select a bumper or the underbody to inspect its tightest position, or scrub a manual crossing. The measured minimum always covers the full profile. Gate reach is checked at the nearer parked bumper corner.",
 limits:"Rigid wheel contacts, a straight underside and synchronised folding leaves are geometric assumptions. Check real tyres, suspension, hinge templates, entrapment protection, anchorage and installation clearances with the relevant professionals.",
 pass:"The catalogue width fits the finished piers, the gate and security leaf clear the measured obstacles, and all three vehicle zones retain positive clearance."
};
const groups=[
 ["Finished opening",true,[
   ["rough","Structural opening",4771,[4300,5500,1]],["left","Left pier finish",50,[0,125,1]],["right","Right pier finish",50,[0,125,1]],
   ["order","Catalogue width",4600,[3800,5400,1]],["fit","Fittings per side",15,[0,50,1]],
   ["system","Gate system","trackless_bifold",[["trackless_bifold","Trackless bi-fold"],["bifold","Bi-fold"],["double_swing","Double swing"]]],
   ["gateAngle","Gate preview",55,[0,90,1],"°"],["cut","Proposal cuts an RC pier",false]
 ]],
 ["Parked vehicle",true,[
   ["vehicle","Vehicle","sedan",[["sedan","Sedan · 4,900 mm"],["suv","SUV · 5,100 mm"],["custom","Custom dimensions"]]],
   ["depth","Bay depth",6750,[5100,7800,25]],["position","Vehicle centre from left",1540,[1050,3650,10]],
   ["frontGap","Space at front wall",350,[100,850,25]],["buffer","Gate buffer",100,[0,350,10]],
   ["wheel","Wheelbase",2875,[2825,3000,5]],["nose","Front overhang",1025,[920,1050,5]],
   ["tail","Rear overhang",1000,[920,1050,5]],["clear","Ground clearance",135,[135,155,1]]
 ]],
 ["Driveway crossing",true,[
   ["show","Vehicle position","critical",[["critical","Governing clearance"],["front","Tightest front"],["belly","Tightest underbody"],["rear","Tightest rear"],["manual","Manual position"]]],
   ["travel","Crossing progress",50,[0,100,1],"%"],["toeRun","Entry transition run",850,[400,1300,25]],["toeRise","Entry transition rise",45,[0,240,5]],
   ["run","Main apron run",2500,[1200,3200,25]],["rise","Main apron rise",290,[30,690,5]],
   ["topRun","Upper transition run",950,[450,1300,25]],["topRise","Upper transition rise",50,[0,200,5]],["threshold","Threshold rise",20,[0,260,5]]
 ]],
 ["Security door",false,[
   ["width","Leaf width",1524,[1100,1750,1]],["height","Leaf height",2438,[2100,2850,1]],
   ["mass","Areal mass",32,[22,45,1],"kg/m²"],["support","Support","pivot",[["pivot","Offset pivot"],["hinges","Edge hinges"]]],
   ["offset","Pivot offset",160,[0,320,5]],["paired","Floor and header pivots",true],
   ["count","Hinge count",5,[3,7,1],""],["heavy","Heavy ball-bearing set",true],
   ["rating","Assembly rating",160,[80,250,5],"kg"],["moment","Rated gravity moment",1000,[400,1800,25],"Nm"],
   ["jamb","Structural jamb anchorage",true],["lintel","Structural lintel anchorage",true],
   ["opening","Travel",90,[60,125,1],"°"],["shoe","Shoe cabinet setback",1270,[200,1800,10]],
   ["column","Column edge from pivot",360,[100,650,5]]
 ]]
];
const faults={order:4877,cut:true,depth:5500,vehicle:"suv",toeRise:185,rise:665,threshold:185,rating:105,shoe:650};
function measurements(base,v){
 const s=structuredClone(base);
 Object.assign(s.gate,{rough_opening_mm:v.rough,left_finish_mm:v.left,right_finish_mm:v.right,catalogue_mm:v.order,
   fit_each_mm:v.fit,kind:v.system,cut_rc:v.cut,bumper_buffer_mm:v.buffer});
 Object.assign(s.parking,{bay_depth_mm:v.depth,front_gap_mm:v.frontGap,center_x_mm:v.position});
 if(v.vehicle==="suv")s.vehicle={width_mm:1980,wheelbase_mm:3000,front_overhang_mm:1050,rear_overhang_mm:1050,clearance_mm:155};
 if(v.vehicle==="custom")Object.assign(s.vehicle,{wheelbase_mm:v.wheel,front_overhang_mm:v.nose,rear_overhang_mm:v.tail,clearance_mm:v.clear});
 const x=v.toeRun+v.run,h=v.toeRise+v.rise;
 s.profile_mm=[[0,0],[v.toeRun,v.toeRise],[x,h],[x+v.topRun,h+v.topRise],[x+v.topRun+450,h+v.topRise+v.threshold]];
 Object.assign(s.door,{width_mm:v.width,height_mm:v.height,areal_mass_kg_m2:v.mass,support:v.support,pivot_offset_mm:v.offset,
   floor_header_set:v.paired,hinge_count:v.count,heavy_ball_bearing:v.heavy,rated_kg:v.rating,rated_moment_nm:v.moment,
   jamb_anchored:v.jamb,lintel_anchored:v.lintel,travel_deg:v.opening});
 s.door.obstacles[0].bounds_mm=[780,v.shoe,1780,v.shoe+350];
 s.door.obstacles[1].bounds_mm=[-700,-180,-v.column,210];
 return s;
}

const rad=Math.PI/180;
function root(fn,a,b){
 const fa=fn(a),fb=fn(b);
 if(Math.abs(fa)<1e-10)return a;
 if(Math.abs(fb)<1e-10)return b;
 if((fa<0)===(fb<0))return null;
 for(let i=0;i<48;i++){const x=(a+b)/2;if((fn(x)<0)===(fa<0))a=x;else b=x;}
 return (a+b)/2;
}
function quadratic(a,b,c){
 if(Math.abs(a)<1e-12)return Math.abs(b)>1e-12?[-c/b]:[];
 const disc=b*b-4*a*c;if(disc<0)return [];
 const q=-.5*(b+(b<0?-1:1)*Math.sqrt(disc));
 return q?[q/a,c/q]:[0];
}
function sweepRoad(points,v){
 const W=v.wheelbase_mm,F=v.front_overhang_mm,R=v.rear_overhang_mm,H=v.clearance_mm;
 const grades=[0,...points.slice(1).map(([x,z],i)=>(z-points[i][1])/(x-points[i][0])),0];
 const xs=points.map(p=>p[0]),index=x=>{const i=xs.findIndex(q=>q>x);return i<0?xs.length:i;};
 const road=x=>{const i=index(x),[u,z]=points[Math.max(0,i-1)];return z+(x-u)*grades[i];};
 function axle(x,sign){
   const z=road(x);
   return x+sign*root(t=>Math.hypot(t,road(x+sign*t)-z)-W,0,W);
 }
 const list=a=>[...new Set(a)].sort((a,b)=>a-b);
 const start=xs[0]-W-F-H,stop=xs.at(-1)+R+H;
 const edges=list([start,stop,...xs,...xs.map(x=>axle(x,-1))]),ends=[-R,0,W,W+F];
 const minima={},zones=["rear","belly","front"];
 function stance(x){
   const u=axle(x,1),z=road(x);
   return {x,z,p:(road(u)-z)/(u-x)};
 }
 // Divide the traverse at axle transitions. For each pair of grades the
 // pitch is monotone. Check its body-end and road-vertex gap extrema.
 for(let i=1;i<edges.length;i++){
   const lo=edges[i-1],hi=edges[i];if(hi-lo<1e-8)continue;
   const mid=(lo+hi)/2,ahead=axle(mid,1),m=grades[index(mid)],n=grades[index(ahead)],delta=(n-m)/W;
   const k=(road(ahead)-n*(ahead-mid)-road(mid))/W;
   const pitch=x=>Math.tan(Math.atan(n)+Math.asin(Math.max(-1,Math.min(1,(k+delta*(x-mid))/Math.hypot(1,n)))));
   const station=p=>mid+((p-n)/Math.hypot(1,p)-k)/delta;
   const endX=(x,u)=>{const p=pitch(x);return x+(u-H*p)/Math.hypot(1,p);};
   const candidates=[lo,hi];
   for(const u of ends){
     const cuts=[lo,hi];
     if(delta&&Math.abs(n-u*delta)>1e-12){
       const p=(H*delta-1)/(n-u*delta),x=station(p);
       if(Math.abs(p)<1&&lo<x&&x<hi){cuts.splice(1,0,x);candidates.push(x);}
     }
     for(let j=1;j<cuts.length;j++){
       const a=cuts[j-1],b=cuts[j],x1=endX(a,u),x2=endX(b,u);
       for(const v of xs)if(Math.min(x1,x2)<v&&v<Math.max(x1,x2))candidates.push(root(x=>endX(x,u)-v,a,b));
     }
     if(delta)for(const g of grades){
       const c=(m-g)*n-delta*(H-g*u);
       if(Math.abs(c)>1e-12){
         const p=-(m-g+delta*(u+g*H))/c,x=station(p);
         if(Math.abs(p)<1&&lo<x&&x<hi)candidates.push(x);
       }
     }
   }
   if(delta){
     const roots=quadratic(2*m*n-1-H*delta,3*(m+n),2-m*n-H*delta);
     const cuts=list([lo,hi,...roots.filter(p=>Math.abs(p)<1).map(station).filter(x=>lo<x&&x<hi)]);
     for(const v of xs){
       const derivative=x=>{
         const p=pitch(x),c=1/Math.hypot(1,p);
         return (m-p)*(1+n*p)*c**3+delta*(v-x+H*p*c);
       };
       for(let j=1;j<cuts.length;j++){
         const x=root(derivative,cuts[j-1],cuts[j]);if(x!==null)candidates.push(x);
       }
     }
   }
   for(const x of list(candidates)){
     const p=pitch(x),z=road(x),c=1/Math.hypot(1,p),cor=ends.map(u=>x+(u-H*p)*c);
     for(const [i,region] of zones.entries()){
       const a=cor[i],b=cor[i+1];
       for(const v of [a,b,...xs.filter(t=>a<t&&t<b)]){
         const body=z+p*(v-x)+H/c,gap=body-road(v);
         if(!minima[region]||gap<minima[region].gap-1e-8)minima[region]={gap,x,z,p,at:v,body};
       }
     }
   }
 }
 const critical=zones.reduce((a,b)=>minima[a].gap<=minima[b].gap?a:b);
 return {minima,critical,start,stop,road,stance};
}
function gateReach(kind,width,x){
 if(x>=width)return 0;
 if(kind==="double_swing")return Math.sqrt(Math.max(0,width**2-x**2));
 const leaf=width/2;
 if(x<=leaf/Math.SQRT2)return Math.sqrt(Math.max(0,leaf**2-x**2));
 return 2*leaf*(1-(x/(2*leaf))**(2/3))**1.5;
}
function contact(rect,r,end){
 if(!r)return null;
 const [x,y,u,v]=rect,events=[0,end,Math.PI/2];
 for(const a of [x,u]){
   if(Math.abs(a)<=r)events.push(Math.acos(a/r));
   for(const b of [y,v])events.push(Math.atan2(b,a));
 }
 for(const b of [y,v])if(b>=0&&b<=r)events.push(Math.asin(b/r),Math.PI-Math.asin(b/r));
 for(const t of events.sort((a,b)=>a-b)){
   if(t<0||t>end)continue;
   let lo=0,hi=r;
   for(const [start,stop,d] of [[x,u,Math.cos(t)],[y,v,Math.sin(t)]]){
     if(Math.abs(d)<1e-12){if(start>0||stop<0)hi=-1;continue;}
     lo=Math.max(lo,Math.min(start/d,stop/d));hi=Math.min(hi,Math.max(start/d,stop/d));
   }
   if(lo<=hi+1e-8)return t;
 }
 return null;
}
function evaluate(s){
 const {check,metrics:m,finish}=audit(),g=s.gate,park=s.parking,v=s.vehicle,d=s.door;
 const width=m.clear_opening_mm=g.rough_opening_mm-g.left_finish_mm-g.right_finish_mm;
 const cat=g.catalogue_mm;
 m.oversize_mm=Math.max(0,cat-width);m.fitting_margin_mm=width-cat-2*g.fit_each_mm;
 check("CLEAR_OPENING",minimum(m.fitting_margin_mm,0),mm(width),"Allow both fittings within the finished opening.",["order","left","right","rough","fit"]);
 check("RC_COLUMN",!g.cut_rc,g.cut_rc?"Cut proposed":"Intact","Do not cut a structural pier to fit a catalogue gate.",["cut"]);
 m.vehicle_length_mm=v.wheelbase_mm+v.front_overhang_mm+v.rear_overhang_mm;
 const bumper=m.bumper_mm=park.bay_depth_mm-park.front_gap_mm-m.vehicle_length_mm;
 check("BAY_DEPTH",minimum(bumper,0),mm(bumper),"Reserve the actual vehicle length and front gap.",["vehicle","depth","frontGap"]);
 const lateral=Math.min(park.center_x_mm,width-park.center_x_mm)-v.width_mm/2;
 check("BAY_WIDTH",minimum(lateral,0),mm(lateral),"Keep the full vehicle between the finished piers.",["position"]);
 const thick=g.leaf_thickness_mm/2,offset=Math.max(0,lateral-(width-cat)/2-thick);
 m.gate_reach_mm=gateReach(g.kind,cat/2,offset)+thick;
 m.bumper_margin_mm=bumper-m.gate_reach_mm-g.bumper_buffer_mm;
 check("GATE_SWING",minimum(m.bumper_margin_mm,0),mm(m.bumper_margin_mm),"Clear the wing and bumper buffer.",["depth","buffer","position","system"]);
 const drive=sweepRoad(s.profile_mm,v);
 for(const [region,code] of [["front","APPROACH"],["belly","BREAKOVER"],["rear","DEPARTURE"]]){
   const gap=m[region+"_gap_mm"]=drive.minima[region].gap;
   check(code,gap>1e-7,mm(gap),"Ease the grade transition to clear the "+region+" of the vehicle.",["rise","toeRise","topRise","threshold","clear"]);
 }
 m.min_clearance_mm=drive.minima[drive.critical].gap;
 m.approach_deg=Math.atan(v.clearance_mm/v.front_overhang_mm)/rad;
 m.breakover_deg=2*Math.atan(2*v.clearance_mm/v.wheelbase_mm)/rad;
 m.departure_deg=Math.atan(v.clearance_mm/v.rear_overhang_mm)/rad;
 const pivot=d.support==="pivot",axis=pivot?d.pivot_offset_mm:0,t=d.thickness_mm/2;
 m.leaf_mass_kg=d.width_mm*d.height_mm*d.areal_mass_kg_m2/1e6+d.hardware_mass_kg;
 m.gravity_moment_nm=m.leaf_mass_kg*9.80665*(d.width_mm/2-axis)/1000;
 m.support_required_kg=pivot?Math.max(150,m.leaf_mass_kg):m.leaf_mass_kg;
 check("SUPPORT_RATING",minimum(d.rated_kg,m.support_required_kg),d.rated_kg+" kg","Rate the complete support set for at least "+fmt(m.support_required_kg)+" kg.",["rating","mass"]);
 check("SUPPORT_MOMENT",minimum(d.rated_moment_nm,m.gravity_moment_nm),fmt(m.gravity_moment_nm)+" Nm","Review the static moment against the assembly rating.",["moment","width","mass"]);
 if(pivot)check("PIVOT_SET",d.floor_header_set&&axis>0,mm(axis),"Use a complete offset floor and header pivot set.",["offset","paired"]);
 else check("HEAVY_HINGES",d.heavy_ball_bearing&&d.hinge_count>=5,d.hinge_count,"Use at least five heavy ball-bearing hinges.",["heavy","count"]);
 for(const key of ["jamb","lintel"]){
   const yes=d[key+"_anchored"];
   check(key.toUpperCase()+"_ANCHOR",yes,yes?"Anchored":"Unconfirmed","Confirm the structural "+key+" anchorage.",[key]);
 }
 m.swing_radius_mm=d.width_mm-axis;
 const contacts=[];
 for(const o of d.obstacles){
   const [x,y,u,v]=o.bounds_mm;
   for(const [a,r,sign] of [[[x-t,y-t,u+t,v+t],m.swing_radius_mm,1],[[-u-t,-v-t,-x+t,-y+t],axis,-1]]){
     const angle=contact(a,r,d.travel_deg*rad);if(angle!==null)contacts.push({angle,kind:o.kind,r,sign});
   }
 }
 m.door_contacts=contacts.length;
 check("DOOR_SWING",!contacts.length,contacts.length+" contacts","Keep the leaf and the short pivot heel clear.",["opening","shoe","column","offset"]);
 return finish({drive,contacts,axis});
}

function draw(d,v,s,r,has){
 const {line,text,box,title,dim,poly,circle}=d,m=r.metrics,car=s.vehicle;
 const mint="#deebe5",sand="#efe8d6",pink="#ffe0d0",grey="#bccbc6";
 title(13,25,"01   PIER OPENING");
 const opening=m.clear_opening_mm,clearColor=has("CLEAR_OPENING","RC_COLUMN")?bad:ink;
 text(413,25,mm(opening)+" clear","end",clearColor,14,true);
 line(428,11,428,257,grey);
 const swing=has("BAY_WIDTH","BAY_DEPTH","GATE_SWING")?bad:good;
 const high=Math.max(2000,m.bumper_mm+1050,v.system==="double_swing"?v.order/2:0);
 const k=Math.min(340/Math.max(opening,v.order),145/(high+Math.max(0,-m.bumper_mm)));
 const x=219-k*opening/2,base=205-k*Math.max(0,-m.bumper_mm),X=u=>x+u*k,Y=z=>base-z*k;
 const vehicleX=X(v.position-car.width_mm/2),vehicleY=Y(m.bumper_mm);
 const carW=k*car.width_mm;
 box(vehicleX,44,carW,vehicleY-44,swing===bad?pink:"#e4e9e9",swing,1.3,{rx:6});
 box(vehicleX+carW*.15,49,carW*.7,Math.max(4,vehicleY-68),"#bcd0d1",ink,1,{rx:3});
 for(const corner of [vehicleX+4,vehicleX+carW*.73])box(corner,vehicleY-9,carW*.21,4,"#ae4c39","none");
 line(vehicleX-5,Y(m.bumper_mm-v.buffer),vehicleX+carW+5,Y(m.bumper_mm-v.buffer),swing,1,dash);
 const hinge=(opening-v.order)/2;
 for(const side of [1,-1]){
   const left=side===1,at=t=>X((left?hinge:opening-hinge)+side*t);
   box(X(left?0:opening)-(left?18:0),base-12,18,24,v.cut?pink:"#cdd8d5",clearColor,1.5);
   const points=Array.from({length:61},(_,i)=>{
     const u=v.order*i/120;return [at(u),Y(gateReach(v.system,v.order/2,u))];
   });
   poly([[at(0),base],...points],"none",swing===bad?"#db4c2a19":"#176b5415");
   poly(points,swing,"none",1.3,dash);
   const l=v.order/(v.system==="double_swing"?2:4),a=v.gateAngle*rad;
   const corner=[at(l*Math.cos(a)),Y(l*Math.sin(a))];
   line(at(0),base,...corner,accent,3.6);
   if(v.system!=="double_swing")line(...corner,at(2*l*Math.cos(a)),base,accent,3.6);
   circle(at(0),base,3.2,paper,accent,1.6);circle(...corner,3.2,paper,accent,1.6);
 }
 line(X(0),base,X(opening),base,clearColor,1.4,dash);
 dim(X(0),X(opening),227,fmt(opening),clearColor);
 text(15,251,m.oversize_mm>0?"Oversize "+mm(m.oversize_mm):"Fit "+mm(m.fitting_margin_mm),"start",clearColor,13,true);
 text(411,251,"Buffer spare "+mm(m.bumper_margin_mm),"end",swing,13,true);

 title(444,25,"02   ENTRANCE LEAF");
 const arm=m.swing_radius_mm,badDoor=has("DOOR_SWING"),doorCol=badDoor?bad:good;
 const unit=.079,DX=u=>560+unit*u,DY=z=>219-unit*z;
 for(const obstacle of s.door.obstacles){
   const [a,b,c,e]=obstacle.bounds_mm,col=r.contacts.some(q=>q.kind===obstacle.kind)?bad:ink;
   box(DX(a),DY(e),(c-a)*unit,(e-b)*unit,col===bad?pink:"#dae1de",col,1.2);
 }
 const tip=(u,a)=>[DX(u*Math.cos(a)),DY(u*Math.sin(a))];
 for(const u of [arm,-r.axis]){
   if(!u)continue;
   const pts=Array.from({length:46},(_,i)=>tip(u,v.opening*i/45*rad));
   poly([[DX(0),DY(0)],...pts],"none",badDoor?"#fb825844":"#abd2c966");
   poly(pts,doorCol,"none",1.7,dash);
 }
 line(...tip(-r.axis,0),...tip(arm,0),ink,2,dash);
 line(...tip(-r.axis,v.opening*rad),...tip(arm,v.opening*rad),doorCol,4);
 circle(DX(0),DY(0),4,ink,paper,1.5);
 for(const c of r.contacts)line(DX(0),DY(0),...tip(c.r*c.sign,c.angle),bad,2,"3 3");
 text(447,54,v.support==="pivot"?"PIVOT":"HINGES","start",muted,13);
 text(446,74,"R "+fmt(arm),"start",doorCol,13);
 text(715,57,"Mass","start",muted,13);
 text(715,78,fmt(m.leaf_mass_kg)+" kg","start",has("SUPPORT_RATING")?bad:ink,14,true);
 text(715,113,"Moment","start",muted,13);
 text(715,134,fmt(m.gravity_moment_nm)+" Nm","start",has("SUPPORT_MOMENT")?bad:ink,14,true);
 text(715,171,"Sweep","start",muted,13);
 text(715,192,v.opening+"°","start",doorCol,14,true);
 text(715,220,r.contacts.length+(r.contacts.length===1?" contact":" contacts"),"start",doorCol,13,true);
 text(447,252,"Heel "+fmt(r.axis)+"   /   cabinet "+fmt(v.shoe),"start",doorCol,13);

 line(12,268,826,268,grey);title(13,292,"03   APRON SECTION");
 const drive=r.drive,manual=v.show==="manual",key=v.show==="critical"?drive.critical:v.show;
 const pose=manual?drive.stance(drive.start+(drive.stop-drive.start)*v.travel/100):drive.minima[key];
 const W=car.wheelbase_mm,R=car.rear_overhang_mm,F=car.front_overhang_mm,H=car.clearance_mm;
 const left=Math.min(-950,pose.x-R-500),right=Math.max(s.profile_mm.at(-1)[0]+950,pose.x+W+F+500);
 const q=Math.min(788/(right-left),151/(s.profile_mm.at(-1)[1]+1750)),cx=(left+right)/2;
 const Xr=u=>420+(u-cx)*q,Zr=h=>471-h*q;
 const road=[[left,0],...s.profile_mm,[right,s.profile_mm.at(-1)[1]]].map(([x,h])=>[Xr(x),Zr(h)]);
 poly([...road,[Xr(right),480],[Xr(left),480]],"none",sand);poly(road,ink,"none",1.8);
 for(const [x,h] of s.profile_mm)circle(Xr(x),Zr(h),2.6,muted,paper,1);
 const cos=1/Math.hypot(1,pose.p),sin=cos*pose.p;
 const point=(u,h)=>[Xr(pose.x+u*cos-h*sin),Zr(pose.z+u*sin+h*cos)];
 const roof=v.vehicle==="suv"?1650:1440;
 const carCol=manual?accent:pose.gap>1e-7?good:bad;
 const shape=[[-R,H],[-R,785],[-R*.5,955],[330,roof],[W*.64,roof],[W+35,900],[W+F-100,750],[W+F,510],[W+F,H]];
 poly(shape.map(p=>point(...p)),ink,"#e1ebed",1.4);
 for(const glass of [[[0,965],[405,roof-88],[W*.31,roof-88],[W*.31,965]],[[W*.34,965],[W*.34,roof-88],[W*.62,roof-88],[W-110,965]]]){
   poly(glass.map(p=>point(...p)),muted,"#b4cbd0",1);
 }
 line(...point(-R,H),...point(W+F,H),carCol,2.2);
 for(const u of [0,W]){
   const [x,y]=point(u,0);circle(x,y-310*q,310*q,"#314946",ink,1);
   circle(x,y-310*q,165*q,"#dce5e2",ink,1);circle(x,y-310*q,55*q,ink,paper,.7);
 }
 if(!manual){
   line(Xr(pose.at),Zr(pose.body),Xr(pose.at),Zr(drive.road(pose.at)),carCol,2.5);
   circle(Xr(pose.at),Zr(drive.road(pose.at)),6,"none",carCol,1.6);
 }
 text(823,292,manual?"Manual · "+v.travel+"%":key.toUpperCase()+" · "+mm(pose.gap),"end",carCol,14,true);
 for(const [i,label] of ["front","belly","rear"].entries()){
   const val=drive.minima[label].gap;
   text(139+280*i,508,(i===1?"UNDERBODY":label.toUpperCase())+" "+mm(val),"middle",val>1e-7?ink:bad,14,true);
 }
 for(const id of ["wheel","nose","tail","clear"])$(id).disabled=v.vehicle!=="custom";
 for(const id of ["offset","paired"])$(id).disabled=v.support!=="pivot";
 for(const id of ["count","heavy"])$(id).disabled=v.support!=="hinges";
 $("travel").disabled=!manual;
 return {note:"Dashed arcs show full travel. The swing preview is independent of the gate audit. Vehicle angles · approach "+fmt(m.approach_deg)+"° · breakover "+fmt(m.breakover_deg)+"° · departure "+fmt(m.departure_deg)+"°.",
   readings:[["Fit margin",mm(m.fitting_margin_mm),"CLEAR_OPENING","RC_COLUMN"],["Bumper spare",mm(m.bumper_margin_mm),"GATE_SWING","BAY_WIDTH","BAY_DEPTH"],
             ["Apron minimum",mm(m.min_clearance_mm),"APPROACH","BREAKOVER","DEPARTURE"],["Leaf moment",fmt(m.gravity_moment_nm)+" Nm","SUPPORT_RATING","SUPPORT_MOMENT","HEAVY_HINGES","PIVOT_SET"]]};
}
function setup(){
 const sync=()=>{
   const type=$("vehicle").value;
   if(type==="custom")return;
   const values=type==="suv"?[3000,1050,1050,155]:[2875,1025,1000,135];
   ["wheel","nose","tail","clear"].forEach((id,i)=>$(id).value=values[i]);
   queue();
 };
 $("vehicle").addEventListener("input",sync);$("stress").addEventListener("click",sync);
}
