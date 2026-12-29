const copy={
 heading:"Read the issued drawing",
 info:"The endpoints and numeric labels of each dimension string are checked against its master within 0.05 mm. The front marker on each seat must point within 60° of the table. Red highlights mark affected geometry.",
 limits:"Layer toggles change visibility. Every layer is still audited and included in the AC1027 file. Export is available after clashes are resolved. The drawing uses native UTF-8 English and Chinese text. Use a CJK-capable CAD font.",
 pass:"Dimension chains close, all text envelopes clear the linework, and the joinery and seating checks pass."
};
const layerKeys=Object.keys(layers);
const groups=[
 ["Drafting and dimensions",true,[
  ["door","Entry opening",900,[750,1250,25]],
  ["drift","Exterior chain error",0,[-3,3,.01]],
  ["sweep","Swing angle",90,[65,110,1],"°"],
  ["labelX","Living label X",2850,[200,5250,25]],
  ["labelY","Living label Y",4500,[150,5800,25]],
  ["overlap","Place both tags together",false]
 ]],
 ["AIA layer visibility",true,layerKeys.map((name,i)=>["layer"+i,name,true])],
 ["Joinery and seating",false,[
  ["counter","Worktop level",850,[800,950,5]],["upper","Upper underside",1450,[1200,1850,10]],
  ["dash","Dashed overhead",true],["sofa","Sofa front",90,[0,360,5],"°"],["chair","Chair front",180,[0,360,5],"°"]
 ]]
];
const faults={drift:1.2,sweep:75,labelX:1350,labelY:625,overlap:true,counter:825,upper:1250,dash:false,sofa:270};
function measurements(base,v){
 const s=structuredClone(base);
 s.doors[0].latch_mm[0]=s.walls[1][0]=600+v.door;
 s.doors[0].sweep_deg=v.sweep;
 s.chains[0].segments_mm=[600,v.door,4850-v.door+v.drift,3550];
 s.rooms[0].at_mm=[v.labelX,v.labelY];
 if(v.overlap)s.rooms[1].at_mm=[v.labelX,v.labelY];
 s.joinery[0].height_mm=v.counter;
 Object.assign(s.joinery[1],{bottom_mm:v.upper,linetype:v.dash?"DASHED":"CONTINUOUS"});
 s.seats[0].front_deg=v.sofa;s.seats[1].front_deg=v.chair;
 return s;
}
const rad=Math.PI/180;
const num=v=>String(Number(v.toFixed(6)));
const corners=([x,y,u,v])=>[[x,y],[u,y],[u,v],[x,v]];
const centre=([x,y,u,v])=>[(x+u)/2,(y+v)/2];
function objects(s){
 const out=[];
 const add=(type,layer,role,points,fields={})=>out.push({type,layer,role,points,...fields});
 const outline=(layer,role,box,fields)=>add("LWPOLYLINE",layer,role,corners(box),fields);
 const line=(layer,role,a,b)=>add("LINE",layer,role,[a,b]);
 for(const [key,layer,name] of [["walls","A-WALL","wall"],["columns","A-COLS","column"],["glazing","A-GLAZ","glass"]])
  s[key].forEach((r,i)=>outline(layer,name+"."+i,r));
 s.doors.forEach((door,i)=>{
  const [x,y]=door.hinge_mm,[u,v]=door.latch_mm,start=Math.atan2(v-y,u-x)/rad,end=start+door.sweep_deg;
  const radius=Math.hypot(u-x,v-y);
  add("ARC","A-DOOR","swing."+i,[[x,y]],{radius,start:(Math.min(start,end)+360)%360,end:(Math.max(start,end)+360)%360});
  line("A-DOOR","leaf."+i,[x,y],[x+radius*Math.cos(end*rad),y+radius*Math.sin(end*rad)]);
 });
 s.joinery.forEach((o,i)=>outline(o.kind==="upper"?"A-JOIN-UPPR":"A-JOIN-BASE",o.kind+"."+i,o.bounds_mm,
     {linetype:o.linetype??(o.kind==="upper"?"DASHED":"CONTINUOUS"),levels:[o.bottom_mm,o.height_mm]}));
 s.fixtures.forEach((o,i)=>outline(["sink","hob"].includes(o.kind)?"A-JOIN-BASE":"A-FURN",o.kind+"."+i,o.bounds_mm));
 s.seats.forEach((o,i)=>{
  outline("A-FURN",o.kind+"."+i+"."+o.focus,o.bounds_mm);
  const [x,y]=centre(o.bounds_mm),[a,b,c,d]=o.bounds_mm,r=.4*Math.min(c-a,d-b);
  const dx=r*Math.cos(o.front_deg*rad),dy=r*Math.sin(o.front_deg*rad);
  line("A-FURN","front."+i,[x,y],[x+dx,y+dy]);
  [-.19,.19].forEach((k,j)=>line("A-FURN",`arrow.${i}.${j}`,[x+dx,y+dy],[x+.7*dx-k*dy,y+.7*dy+k*dx]));
 });
 s.electrical_mm.forEach(([x,y],i)=>{
  for(const k of [0,1])line("M-ELEC",`power.${i}.${k}`,[x-65*k,y-65*(1-k)],[x+65*k,y+65*(1-k)]);
 });
 s.rooms.forEach((r,i)=>add("MTEXT","A-ANNO-TEXT","room."+i,[r.at_mm],{text:tags[r.kind],height:r.height_mm,vertical:false}));
 const layer="A-ANNO-DIMS";
 s.chains.forEach((c,i)=>{
  const vertical=c.axis==="y",point=(u,v)=>vertical?[v,u]:[u,v];
  let x=c.start_mm;
  [...c.segments_mm,c.overall_mm].forEach((width,j)=>{
   const total=j===c.segments_mm.length,a=total?c.start_mm:x,b=a+width,y=c.baseline_mm+(total?c.side*360:0);
   line(layer,total?`master.${i}.${c.scope}`:`segment.${i}.${j}`,point(a,y),point(b,y));
   add("MTEXT",layer,total?"total."+i:`label.${i}.${j}`,[point((a+b)/2,y+c.side*145)],
       {text:num(width),height:dimHeight,vertical});
   [a,b].forEach((pos,k)=>{
    if(!k&&j&&!total)return;
    line(layer,total?`end.${i}.${k}`:`tick.${i}.${j+k}`,point(pos-50,y-50),point(pos+50,y+50));
   });
   x=b;
  });
 });
 return out;
}

function dxfFile(s,hidden=[]){
 const entities=objects(s),xs=[],ys=[];
 for(const obj of entities){
  for(const [x,y] of obj.points){xs.push(x);ys.push(y);}
  if(obj.type==="MTEXT"){
   const [a,b,c,d]=boxFor(obj);xs.push(a,c);ys.push(b,d);
  }
  if(obj.type==="ARC"){
   const [[x,y]]=obj.points,r=obj.radius;xs.push(x-r,x+r);ys.push(y-r,y+r);
  }
 }
 const x=Math.min(...xs),y=Math.min(...ys),u=Math.max(...xs),v=Math.max(...ys);
 let header=dxfHeader.replace("@x0",num(x)).replace("@y0",num(y)).replace("@x1",num(u)).replace("@y1",num(v))
  .replace("@cx",num((x+u)/2)).replace("@cy",num((y+v)/2)).replace("@height",num(1.15*Math.max(v-y,(u-x)/1.5)));
 for(const layer of hidden){
  const before=`2\n${layer}\n70\n0\n62\n`;
  header=header.replace(before+layers[layer][0]+"\n",before+"-"+layers[layer][0]+"\n");
 }
 const body=[];
 for(const [i,obj] of entities.entries()){
  const {type,layer,role,points}=obj,[[x,y]]=points;
  body.push(0,type,5,(i+256).toString(16).toUpperCase(),330,"40",100,"AcDbEntity",8,layer,6,obj.linetype??"BYLAYER");
  if(type==="LWPOLYLINE"){
   body.push(100,"AcDbPolyline",90,points.length,70,1);
   for(const [a,b] of points)body.push(10,num(a),20,num(b));
  }else{
   body.push(100,{ARC:"AcDbCircle",LINE:"AcDbLine",MTEXT:"AcDbMText"}[type],10,num(x),20,num(y),30,0);
   if(type==="LINE")body.push(11,num(points[1][0]),21,num(points[1][1]),31,0);
   else if(type==="ARC")body.push(40,num(obj.radius),100,"AcDbArc",50,num(obj.start),51,num(obj.end));
   else body.push(40,num(obj.height),41,0,71,5,72,1,1,obj.text,7,"ARCHLUX",11,Number(!obj.vertical),21,Number(obj.vertical),31,0);
  }
  body.push(1001,"ARCHLUX",1000,role);
  for(const level of obj.levels??[])body.push(1040,num(level));
 }
 return (header+body.join("\n")+"\n"+dxfTrailer).replaceAll("\n","\r\n");
}

function boxFor(obj){
 const [[x,y]]=obj.points;
 let w=obj.height*Array.from(obj.text).reduce((n,c)=>n+(c.codePointAt(0)>127?1.12:.8),0),h=obj.height*1.45;
 if(obj.vertical)[w,h]=[h,w];
 return [x-w/2-10,y-h/2-10,x+w/2+10,y+h/2+10];
}
function cutsLine(a,b,box){
 let low=0,high=1;
 for(let i=0;i<2;i++){
  const delta=b[i]-a[i];
  if(!delta){if(a[i]<box[i]||a[i]>box[i+2])return false;}
  else{
   const u=(box[i]-a[i])/delta,v=(box[i+2]-a[i])/delta;
   low=Math.max(low,Math.min(u,v));high=Math.min(high,Math.max(u,v));
   if(low>high)return false;
  }
 }
 return true;
}
function cutsArc(o,rect){
 const [[x,y]]=o.points,r=o.radius,angles=[o.start*rad,o.end*rad];
 for(const i of [0,2]){
  const a=(rect[i]-x)/r,b=(rect[i+1]-y)/r;
  if(Math.abs(a)<=1)angles.push(Math.acos(a),-Math.acos(a));
  if(Math.abs(b)<=1)angles.push(Math.asin(b),Math.PI-Math.asin(b));
 }
 return angles.some((t,i)=>{
  if(i>1&&(t/rad-o.start+360)%360>(o.end-o.start+360)%360+1e-8)return false;
  const px=x+r*Math.cos(t),py=y+r*Math.sin(t);
  return px>=rect[0]-1e-8&&px<=rect[2]+1e-8&&py>=rect[1]-1e-8&&py<=rect[3]+1e-8;
 });
}

function evaluate(s){
 const {metrics:m,check,finish}=audit(),entities=objects(s),hits=[],rects=[],dots=[];
 check("CLOSED_OUTLINES",true,"Closed","Close all wall and furniture outlines.");
 check("OVERHEAD_LAYER",true,"DASHED","Use a defined overhead line type.");
 for(const [i,o] of s.doors.entries())check("DOOR_SWING",Math.abs(o.sweep_deg)===90,o.sweep_deg+"°","Restore a 90° swing.",["sweep"],"door "+(i+1));
 for(const o of s.joinery){
  if(o.kind==="base")check("BASE_COUNTER",Math.abs(o.height_mm+o.bottom_mm-850)<=.05,mm(o.height_mm+o.bottom_mm),
     "Coordinate the top at 850 mm.",["counter"]);
  else{
   check("OVERHEAD_HEIGHT",minimum(o.bottom_mm,1400),mm(o.bottom_mm),"Raise the underside to at least 1,400 mm.",["upper"]);
   check("OVERHEAD_DASH",o.linetype==="DASHED",o.linetype,"Keep sink and hob outlines visible below a dashed upper.",["dash"]);
  }
 }
 for(const o of s.seats){
  const [x,y]=centre(o.bounds_mm),[a,b]=centre(s.fixtures[o.focus].bounds_mm),t=o.front_deg*rad;
  const dot=((a-x)*Math.cos(t)+(b-y)*Math.sin(t))/Math.hypot(a-x,b-y);
  dots.push(dot);
  check("SEAT_FACING",minimum(dot,.5),dot.toFixed(3),"Turn the seat toward its table.",[o.kind],o.kind);
 }
 const closure=s.chains.map((c,i)=>{
  const sum=c.segments_mm.reduce((a,b)=>a+b,0),gap=Math.abs(sum-c.overall_mm);
  const ok=gap<=tolerance+1e-8,info=gap.toFixed(2)+" mm",key="string "+(i+1);
  check("DIMENSION_CLOSURE",ok,info,"Match the sum to the master within 0.05 mm.",["drift"],key);
  check("DIMENSION_STATIONS",ok,info,"Reconcile the last tick with the master.",["drift"],key);
  check("DIMENSION_LABEL",true,"0.00 mm","Keep displayed labels equal to the lines.",[],key);
  return {sum,gap,ok};
 });
 for(const label of entities.filter(o=>o.type==="MTEXT")){
  const rect=boxFor(label);
  for(const other of entities){
   if(other.type==="MTEXT")continue;
   const p=other.points;
   const cuts=other.type==="ARC"?cutsArc(other,rect):p.some((a,i)=>
    (i<p.length-1||other.type==="LWPOLYLINE")&&cutsLine(a,p[(i+1)%p.length],rect));
   if(cuts)hits.push({label:label.role,other:other.role,code:"TEXT_OVER_LINE"});
  }
  for(const [tag,b] of rects){
   if(b[0]<=rect[2]&&b[2]>=rect[0]&&b[1]<=rect[3]&&b[3]>=rect[1])
    hits.push({label:label.role,other:tag,code:"LABEL_OVERLAP"});
  }
  rects.push([label.role,rect]);
 }
 for(const [code,reason] of [["TEXT_OVER_LINE","Move the tag clear of all linework and arcs."],["LABEL_OVERLAP","Separate the two room tags."]]){
  const n=hits.filter(h=>h.code===code).length;
  check(code,!n,n+" hits",reason,code==="LABEL_OVERLAP"?["overlap"]:["labelX","labelY"]);
 }
 Object.assign(m,{entity_count:entities.length,layer_count:layerKeys.length,chain_count:closure.length,
  max_drift_mm:Math.max(...closure.map(c=>c.gap)),collision_count:hits.length,room_count:s.rooms.length,
  swing_count:s.doors.length,upper_count:1,min_facing_cosine:Math.min(...dots)});
 return finish({entities,closure,collisions:hits,dots});
}
function hiddenLayers(v){return layerKeys.filter((_,i)=>!v["layer"+i]);}
function setup(){
 const btn=element("button");btn.className="primary";btn.id="downloadDxf";btn.textContent="Download DXF";btn.type="button";
 $("export").classList.remove("primary");$("export").after(btn);
 btn.addEventListener("click",()=>{
  refresh();if(btn.disabled)return;
  save(dxfFile(read(),hiddenLayers(current())),"architectural-mm.dxf","application/dxf;charset=utf-8");
 });
}
function draw(d,v,s,r,has){
 const {line,box,text,title,path,poly}=d,m=r.metrics,k=.0645,X=x=>75+x*k,Y=y=>425-y*k;
 const P=([x,y])=>[X(x),Y(y)];
 const hidden=hiddenLayers(v),grey="#b8c9c5",dim="#495e67",blue="#226685",gold="#9c5014";
 const conflict=new Set(r.collisions.flatMap(c=>[c.label,c.other]));
 const colors={"A-DOOR":gold,"A-GLAZ":blue,"A-JOIN-UPPR":accent,"A-JOIN-BASE":good,"A-FURN":ink,"M-ELEC":"#694492","A-ANNO-DIMS":dim};
 title(15,23,"01   MODELSPACE");text(656,23,"1:1 mm · AC1027","end",muted,13);
 line(675,9,675,512,grey);
 const marks=(p,role)=>conflict.has(role)||role.startsWith("swing")&&has("DOOR_SWING")||
  role.startsWith("upper")&&has("OVERHEAD_HEIGHT","OVERHEAD_DASH")||role.startsWith("base")&&has("BASE_COUNTER")||
  role.match(/^(front|arrow|sofa|chair)/)&&r.dots[Number(p[1])]<.5-1e-9||
  role.match(/^(master|segment|total|label|end|tick)/)&&!r.closure[Number(p[1])].ok;
 for(const o of r.entities){
  if(hidden.includes(o.layer))continue;
  const p=o.role.split("."),alert=marks(p,o.role),c=alert?bad:colors[o.layer]??ink;
  const pts=o.points.map(P);
  if(o.type==="LINE"){
   line(...pts[0],...pts[1],c,o.layer==="A-ANNO-DIMS"?1:1.5);
  }else if(o.type==="LWPOLYLINE"){
   const fill=p[0]==="wall"?"#dbe4e2":p[0]==="column"?"#8ca29e":p[0]==="base"?"#e5f3ee":p[0]==="glass"?"#bbdfeb":
    o.layer==="A-FURN"?"#f5f6f3":"none";
   poly([...pts,pts[0]],c,fill,alert?2.2:1.35,o.linetype==="DASHED"?"7 4":"");
  }else if(o.type==="ARC"){
   const [[x,y]]=pts,rr=o.radius*k;
   const at=t=>[x+rr*Math.cos(t*rad),y-rr*Math.sin(t*rad)].join(",");
   path("M"+at(o.start)+" A"+rr+" "+rr+" 0 0 0 "+at(o.end),c,"none",alert?2.4:1.5);
  }else{
   const [[x,y]]=pts;
   if(alert){
    const [a,b,u,w]=boxFor(o);box(X(a)-2,Y(w)-2,(u-a)*k+4,(w-b)*k+4,"#ffe0c494",bad,1.2);
   }
   const room=o.layer==="A-ANNO-TEXT";
   const tag=text(x,y,o.text,"middle",c,room?13:10.5,room||alert);
   tag.setAttribute("dominant-baseline","central");
   if(room)tag.setAttribute("font-family","Arial, sans-serif");
   if(o.vertical)tag.setAttribute("transform",`rotate(-90 ${x} ${y})`);
  }
 }
 line(535,506,599.5,506,ink,2);
 for(const x of [535,599.5])line(x,502,x,510);
 text(527,510,"1 m","end",muted,12);
 title(692,23,"02   CLOSURE");
 for(const [i,c] of s.chains.entries()){
  const y=58+i*107,a=r.closure[i],col=a.ok?good:bad;
  text(693,y,c.axis.toUpperCase()+" · "+c.scope.toUpperCase(),"start",muted,12,true);
  text(693,y+22,"Σ "+a.sum.toFixed(2),"start",ink,14);
  text(693,y+41,"M "+c.overall_mm.toFixed(2),"start",ink,14);
  text(693,y+65,"Δ "+a.gap.toFixed(2)+" mm","start",col,14,true);
  line(693,y+84,825,y+84,grey);
 }
 title(692,394,"03   AUDIT");
 for(const [i,label] of ["Sofa","Chair"].entries()){
  const ok=r.dots[i]>=.5-1e-9;
  text(693,422+24*i,label,"start",ink,13);
  text(825,422+24*i,ok?"FACING":"TURN","end",ok?good:bad,13,true);
 }
 text(693,479,hidden.length+" layers off","start",muted,13);
 text(693,504,r.collisions.length+" text hits","start",m.collision_count?bad:good,13,true);
 $("downloadDxf").disabled=!r.passed;
 return {note:r.passed?"DXF ready. Dimensions are in millimetres. Layer visibility is preserved in the downloaded file.":
  "DXF is on hold. Clear every finding, including those on hidden layers. The JSON input and marked SVG remain available.",
  readings:[["Max drift",m.max_drift_mm.toFixed(2)+" mm","DIMENSION_CLOSURE"],["Text hits",m.collision_count,"TEXT_OVER_LINE","LABEL_OVERLAP"],
  ["Layers on",layerKeys.length-hidden.length+" / "+layerKeys.length],["Entities",m.entity_count]]};
}
