const copy={
 heading:"Move the observer",
 info:"Drag across the room, tap a position or use the Observer X slider with the arrow keys. The audit checks both side coves at 1,150 and 1,650 mm eye levels across the span, even when viewing just one section.",
 limits:"This is a two-dimensional geometric screen. Check luminance, hanger loads, service access, drainage details and electrical installation with the relevant specialists and product drawings.",
 pass:"The emitter stays hidden across the sampled span. The upper wash, cassette, gravity drain, track and curtain pocket clear their limits."
};
const groups=[
 ["Observer and L-lip",true,[
  ["profile","Displayed section","arch",[["arch","Tunnel arch"],["cove","Straight ceiling"]]],
  ["observer","Observer X",2150,[320,4480,5]],["lip","Lip above LED",45,[-25,105,1]],
  ["inset","Emitter setback",90,[25,150,1]],["drop","Emitter to soffit",190,[110,270,5]],
  ["spring","Arch spring",1760,[1450,1900,10]],["down","Downward return",0,[0,65,1]]
 ]],
 ["Cassette and condensate",true,[
  ["plenum","Plenum",400,[260,480,5]],["body","Cassette body",280,[225,320,1]],
  ["hanger","Hanger allowance",35,[15,75,1]],["run","Pipe run",4500,[500,9000,100]],
  ["fall","Measured pipe fall",50,[0,125,1]],["hatch","Clear hatch side",480,[300,600,5]]
 ]],
 ["240 V plaster-in track",false,[
  ["route","Recess location","between_battens",[["between_battens","Between battens"],["furring","Steel furring"],["beam","RC beam"]]],
  ["board","Board thickness",12.5,[9,18,.5]],["layers","Board layers",1,[[1,"One layer"],[2,"Two layers"]]],
  ["recess","Track recess",30,[10,85,1]],["bay","Clear batten spacing",80,[15,100,1]],
  ["flange","Plaster wings present",true]
 ]],
 ["Curtain pocket",false,[
  ["kind","Track arrangement","motorized_double",[["single","Single"],["double","Double"],["motorized_double","Double motorised"]]],
  ["pelmet","Pelmet clear width",225,[100,300,5]]
 ]]
];
const faults={observer:420,lip:2,down:22,plenum:315,fall:20,hatch:400,route:"beam",pelmet:170};
function measurements(base,v){
 const s=structuredClone(base);
 s.observer_mm=v.observer;s.slab_mm=s.ceiling_mm+v.plenum;
 Object.assign(s.cove,{lip_above_led_mm:v.lip,setback_mm:v.inset,drop_mm:v.drop,downstand_mm:v.down});
 s.arch.spring_mm=v.spring;
 Object.assign(s.cassette,{body_mm:v.body,hanger_mm:v.hanger,run_mm:v.run,fall_mm:v.fall,hatch_width_mm:v.hatch,hatch_depth_mm:v.hatch});
 Object.assign(s.track,{flanged:v.flange,board_mm:v.board,layers:v.layers,route:v.route,recess_mm:v.recess,bay_width_mm:v.bay});
 s.pelmet={kind:v.kind,clear_width_mm:v.pelmet};
 return s;
}
function evaluate(s){
 const {check,metrics:m,finish}=audit(),c=s.cove,a=s.arch,ac=s.cassette,t=s.track;
 const span=s.span_mm,high=s.ceiling_mm,p=c.shelf_mm,inset=c.setback_mm,lip=c.lip_above_led_mm;
 const near=p+150,R=span**2/(8*a.rise_mm)+a.rise_mm/2;
 const arch=x=>a.spring_mm+a.rise_mm-R+Math.sqrt(Math.max(0,R**2-(x-span/2)**2));
 check("ARCH_CROWN",high>=a.spring_mm+a.rise_mm,mm(a.spring_mm+a.rise_mm),"Keep the arch crown within finished ceiling.",["spring"]);
 check("L_LIP",lip>=40,mm(lip),"Provide 40 mm of L-lip above the tape.",["lip"]);
 check("TOP_FLUSH",!c.downstand_mm,mm(c.downstand_mm),"Remove the soffit downstand to avoid a dark band.",["down"]);
 const viewers=new Set(Array.from({length:17},(_,i)=>near+(span-2*near)*i/16));viewers.add(s.observer_mm);
 const sections={};m.ray_count=0;m.visible_rays=0;m.wash_clearance_mm=Infinity;
 for(const kind of ["cove","arch"]){
   const upper=kind==="arch"?a.spring_mm:high,z=upper-c.drop_mm,top=z+lip,base=z-c.emitter_rise_mm;
   const end=p+c.wash_run_mm,target=kind==="arch"?arch(end):high;
   const wash=(target-z)*(inset-c.lip_thickness_mm)/(inset+c.wash_run_mm)-lip;
   const rays=[];
   for(const viewer of [...viewers].sort((a,b)=>a-b))for(const eye of [1150,1650])for(const right of [false,true]){
     const world=x=>right?span-x:x;
     const emitter=p-inset,slope=(eye-z)/(world(viewer)-emitter);
     const front=z+slope*inset,back=z+slope*(inset-c.lip_thickness_mm);
     let shield,hit;
     if(front<base){shield="shelf";hit=[world(emitter-c.emitter_rise_mm/slope),base];}
     else if(front<=top+1e-9){shield="lip";hit=[world(p),front];}
     else if(back<=top+1e-9){shield="lip";hit=[world(emitter+lip/slope),top];}
     else{shield="visible";hit=[world(emitter),z];}
     rays.push({eye,right,viewer,hit,shield,emitter:[world(emitter),z],front,back,slope});
   }
   const visible=rays.filter(r=>r.shield==="visible").length;
   check("BARE_LED",!visible,visible+" rays","Conceal the diode from both standing and seated observers.",["lip","inset","spring"],kind);
   check("WASH_CLEARANCE",wash>1e-9,mm(wash),"Let the far wash ray pass over the lip.",["lip","inset","drop"],kind);
   sections[kind]={upper,z,top,base,end,target,rays,visible,wash};
   m.visible_rays+=visible;m.ray_count+=rays.length;m.wash_clearance_mm=Math.min(wash,m.wash_clearance_mm);
 }
 m.plenum_mm=s.slab_mm-high;m.actual_fall_mm=ac.fall_mm;m.required_fall_mm=ac.run_mm/100;
 m.required_plenum_mm=ac.body_mm+ac.hanger_mm+Math.max(ac.fall_mm,m.required_fall_mm);
 m.plenum_spare_mm=m.plenum_mm-m.required_plenum_mm;
 m.hatch_clear_mm=[ac.hatch_width_mm-ac.obstruction_mm,ac.hatch_depth_mm-ac.obstruction_mm];
 check("CASSETTE_BODY",between(ac.body_mm,240,298),mm(ac.body_mm),"Review the 240–298 mm body range.",["body"]);
 check("CONDENSATE_FALL",minimum(ac.fall_mm,m.required_fall_mm),mm(ac.fall_mm),"Provide "+mm(m.required_fall_mm)+" fall over this run.",["fall","run"]);
 check("PLENUM",minimum(m.plenum_spare_mm,0),mm(m.plenum_mm),"Reserve "+mm(m.required_plenum_mm)+" for unit, hangers and drain.",["plenum","body"]);
 check("ACCESS_HATCH",Math.min(...m.hatch_clear_mm)>=450,m.hatch_clear_mm.join(" × "),"Leave 450 × 450 mm clear for service.",["hatch"]);
 check("TRACK_SYSTEM",t.voltage_v===240&&t.flanged,t.flanged?"Flanged":"No flange","Confirm a flanged 240 V system.",["flange"]);
 check("BOARD",between(t.board_mm,12,15),mm(t.board_mm),"Use 12–15 mm per board layer.",["board"]);
 let available=t.board_mm*t.layers;
 if(t.route==="between_battens"){
   if(t.recess_mm>available)check("BATTEN_WIDTH",t.bay_width_mm>=t.body_width_mm,mm(t.bay_width_mm),"Keep 26 mm clear between battens.",["bay"]);
   available+=t.bay_depth_mm;
 }
 m.track_available_mm=Math.min(available,m.plenum_mm);m.track_spare_mm=m.track_available_mm-t.recess_mm;
 check("TRACK_CLASH",minimum(m.track_spare_mm,0),mm(m.track_spare_mm),"Allow the full track recess clear of structure.",["route","recess","layers"]);
 const limit=m.required_pelmet_mm={single:150,double:200,motorized_double:220}[s.pelmet.kind];
 check("PELMET",s.pelmet.clear_width_mm>=limit,mm(s.pelmet.clear_width_mm),"Keep at least "+limit+" mm clear for the tracks.",["pelmet","kind"]);
 return finish({sections,arch});
}
const roomX=x=>29+x*.099;
function draw(d,v,s,r,has){
 const {text,line,box,path,circle,poly,title,dim,vdim,arrow}=d,m=r.metrics,t=r.sections[v.profile],p=s.cove.shelf_mm;
 const x=roomX,z=a=>334-a*.099,span=s.span_mm;
 const eyes=t.rays.filter(a=>a.viewer===v.observer);
 title(14,27,"01   "+(v.profile==="arch"?"TUNNEL ARCH":"STRAIGHT COVE"));
 text(511,27,"Eye 1150 / 1650","end",muted,13);
 line(528,12,528,366,"#cad4d3");
 const curve=Array.from({length:101},(_,i)=>[x(span*i/100),z(v.profile==="arch"?r.arch(span*i/100):s.ceiling_mm)]);
 box(x(0),z(s.ceiling_mm),span*.099,s.ceiling_mm*.099,"#f1f4f5","none");
 poly([[x(0),334],...curve,[x(span),334]],ink,paper,1.4);
 for(const mirror of [false,true]){
   const at=u=>x(mirror?span-u:u);
   poly([[at(p-v.inset),z(t.z)],[at(t.end),z(t.target)],[at(0),z(t.upper)]],"none",t.wash>0?"#ffefc5":"#fdd8c8");
   line(at(0),z(t.base),at(p),z(t.base),ink,3);line(at(p),z(t.base),at(p),z(t.top),ink,2.8);
   circle(at(p-v.inset),z(t.z),3.8,"#efb540","#70511b",1);
 }
 const px=x(v.observer),seated=z(1150),standing=z(1650);
 const direct=eyes.some(a=>a.shield==="visible");
 for(const eye of [1150,1650]){
   const pair=eyes.filter(a=>a.eye===eye);
   poly([[px,z(eye)],...pair.map(a=>[x(a.hit[0]),z(a.hit[1])])],"none",eye===1650?"#7366ae0c":"#198b7a12");
 }
 for(const a of eyes){
   const col=a.shield==="visible"?bad:a.eye===1650?accent:good;
   line(px,z(a.eye),x(a.hit[0]),z(a.hit[1]),col,1.6,a.eye===1150?dash:"");
   circle(x(a.hit[0]),z(a.hit[1]),3.3,col,paper,1);
 }
 line(px,standing,px,334,muted,1,dash);
 for(const [sy,color] of [[standing,accent],[seated,good]]){
   path("M"+(px-11)+" "+sy+"q11 -13 22 0q-11 13 -22 0Z",color,paper,1.6);circle(px,sy,3.3,color,color);
 }
 box(px-14,313,28,16,accent,accent,1,{rx:3});
 path("M"+(px-8)+" 321h16m-4 -4 4 4 -4 4m-8 -8 -4 4 4 4",paper,"none",1.5);
 // Only this surface captures horizontal drag. The native range remains
 // available for tap-to-position and arrow-key operation.
 box(25,42,484,299,"transparent","none",0,{"data-drag":"observer",style:"cursor:grab;touch-action:pan-y"});
 text(266,359,"Drag observer · X "+mm(v.observer)+" · "+(direct?"BARE LED":"SHIELDED"),"middle",direct?bad:ink,14,true);
 title(547,27,"02   LED SHIELD");
 const right=v.observer>span/2,active=eyes.filter(e=>e.right===right);
 const q=.72,ky=Math.min(.94,186/(t.target-t.z)),dx=u=>559+q*u,dy=h=>257-(h-t.z)*ky;
 const led=p-v.inset,lipColor=has("L_LIP")?bad:ink;
 line(dx(0),dy(t.upper),dx(0),dy(t.base),ink,2);
 const upper=Array.from({length:49},(_,i)=>[dx(t.end*i/48),dy(v.profile==="arch"?r.arch(t.end*i/48):s.ceiling_mm)]);
 poly(upper,ink,"none",2);
 poly([[dx(led),dy(t.z)],[dx(t.end),dy(t.target)],...upper.toReversed()],"none","#ffdf8c55");
 if(v.down)line(dx(t.end),dy(t.target),dx(t.end),dy(t.target-v.down),bad,6);
 const base=dy(t.base),top=dy(t.top),edge=dx(p);
 box(dx(0),base,q*p,7,"#b9c8c5");
 box(dx(p-12.5),top,12.5*q,Math.max(.1,base-top),"#b9c8c5",lipColor,1.5);
 box(dx(led)-10,dy(t.z),20,base-dy(t.z),"#506561");
 line(dx(led),dy(t.z),dx(t.end),dy(t.target),t.wash>0?"#b3750f":bad,2.1);
 for(const a of active){
   const col=a.shield==="visible"?bad:a.eye===1650?accent:good;
   const start=Math.min(t.end,right?span-v.observer:v.observer,led+(a.slope<0?32:200)/(ky*Math.max(.01,Math.abs(a.slope))));
   const hit=right?span-a.hit[0]:a.hit[0];
   line(dx(start),dy(t.z+(start-led)*a.slope),dx(hit),dy(a.hit[1]),col,1.7,a.eye===1150?dash:"");
   circle(dx(hit),dy(a.hit[1]),3.3,col,paper);
 }
 circle(dx(led),dy(t.z),5,"#fcc858","#70511b",1.4);
 dim(dx(led),edge,302,fmt(v.inset));
 text(821,302,"Lip "+fmt(v.lip),"end",lipColor,13,true);
 text(546,333,"Wash "+mm(t.wash),"start",t.wash>0?good:bad,14,true);
 text(546,357,"Solid standing · dashed seated","start",muted,13);
 line(10,377,831,377,"#cad4d3");line(528,386,528,514,"#cad4d3");
 title(14,401,"03   CASSETTE + GRAVITY FALL");
 const scale=80/Math.max(v.plenum,m.required_plenum_mm),slab=416,soffit=slab+scale*v.plenum,low=slab+scale*(v.hanger+v.body);
 box(27,slab-6,474,6,"#c4cdcb","none");line(27,slab,501,slab);
 line(27,soffit,501,soffit,has("PLENUM")?bad:ink,2);
 for(const xx of [69,206])line(xx,slab,xx,slab+scale*v.hanger,ink,2.5);
 box(53,slab+scale*v.hanger,169,v.body*scale,has("CASSETTE_BODY")?"#ffdfcf":light);
 text(137,slab+scale*(v.hanger+v.body/2)+4,fmt(v.body)+" body");
 const pipe=has("CONDENSATE_FALL","PLENUM")?bad:good;
 line(222,low,479,low+v.fall*scale,pipe,3);
 text(359,442,"Run "+fmt(v.run),"middle",muted,13);
 text(358,462,"Fall "+fmt(v.fall)+" / "+fmt(m.required_fall_mm),"middle",pipe,13,true);
 text(26,518,"Plenum "+fmt(v.plenum)+"   ·   hatch "+fmt(v.hatch)+" × "+fmt(v.hatch),"start",has("ACCESS_HATCH")?bad:muted,13);
 title(547,401,"04   240 V TRACK");
 const unit=.91,tx=610,board=v.board*v.layers*unit;
 const trackBad=has("TRACK_CLASH","BATTEN_WIDTH","TRACK_SYSTEM","BOARD");
 const clear=v.route==="between_battens"?v.bay*unit:0;
 for(let i=0;i<v.layers;i++)box(547,501-board+i*v.board*unit,127,unit*v.board,"#e8e0ce");
 box(547,428,63-clear/2,501-board-428,"#c9d1d0");
 box(tx+clear/2,428,64-clear/2,501-board-428,"#c9d1d0");
 box(tx-13*unit,501-v.recess*unit,26*unit,v.recess*unit,trackBad?"#f8c3ab":paper,trackBad?bad:ink,1.6);
 if(v.flange)line(tx-25,501,tx+25,501,trackBad?bad:ink,3.5);
 text(695,441,"Recess","start",muted,13);text(695,462,mm(v.recess),"start",trackBad?bad:ink,14,true);
 text(694,490,"Spare","start",muted,13);text(694,511,mm(m.track_spare_mm),"start",trackBad?bad:good,14,true);
 $("bay").disabled=v.route!=="between_battens";
 return {note:"Both sections checked. "+v.hatch+" mm square hatch · "+v.pelmet+" mm curtain pocket against a "+m.required_pelmet_mm+" mm minimum. Detail heights exaggerated.",
  readings:[["Bare LED rays",m.visible_rays+" / "+m.ray_count,"BARE_LED"],["Wash margin",mm(m.wash_clearance_mm),"WASH_CLEARANCE","TOP_FLUSH"],
    ["Plenum spare",mm(m.plenum_spare_mm),"PLENUM","CONDENSATE_FALL"],["Track spare",mm(m.track_spare_mm),"TRACK_CLASH","BATTEN_WIDTH"]]};
}
function setup(){
 let pointer=null,delta=0;
 function local(e){return new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());}
 function move(e){
   if(e.pointerId!==pointer)return;
   const x=(local(e).x-29-delta)/.099;
   $("observer").value=Math.round(Math.max(320,Math.min(4480,x))/5)*5;
   queue();
 }
 svg.addEventListener("pointerdown",e=>{
   if(!e.isPrimary||e.button!==0||!e.target.dataset.drag)return;
   const diff=local(e).x-roomX(Number($("observer").value));delta=Math.abs(diff)<18?diff:0;
   pointer=e.pointerId;svg.setPointerCapture(pointer);move(e);
 });
 svg.addEventListener("pointermove",move);
 svg.addEventListener("lostpointercapture",()=>{pointer=null;});
}
