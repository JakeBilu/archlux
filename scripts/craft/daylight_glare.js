const copy={
 heading:"Read the daylight study",
 info:"The heatmap shows lux at the workplane. The amber outline tracks the direct beam there and the dashed outline shows its floor footprint. Switch between solar time and UTC+8 to see the longitude correction. The path uses true north.",
 limits:"The sky integral and one diffuse bounce give a design estimate. sDA and ASE are proxies from hourly midpoints on 12 representative days, without weather data. Screen and pillow values use their actual height and surface normal.",
 pass:"Median illuminance reaches the selected target and direct light at each marked target stays within 2,500 lux for this hour."
};
const months=["January","February","March","April","May","June","July","August","September","October","November","December"];
const glassChoices=[["clear","Clear · VT 0.82"],["low_e","Low-E · VT 0.55"],["tinted","Tinted · VT 0.44"],["solar_control","Solar control · VT 0.32"]];
const groups=[
 ["Sun and time",true,[
   ["month","Month · day 21",4,months.map((m,i)=>[i+1,m])],["hour","Hour",15.5,[5,20,.25],"h"],
   ["basis","Clock","solar",[["solar","Apparent solar time"],["civil","Local clock · UTC+8"]]],
   ["latitude","Latitude",1.5,[1,5,.1],"°N"],["longitude","Longitude",103.75,[99,120,.25],"°E"],
   ["targetLux","Median target",200,[150,300,25],"lx"]
 ]],
 ["Façade",true,[
   ["windowOn","Side window",true],
   ["face","Orientation","W",[["W","West"],["E","East"],["N","North"],["S","South"]]],
   ["glass","Window glass","low_e",glassChoices],["projection","Overhang",1600,[0,3200,25]],
   ["width","Opening width",2700,[850,3900,50]],["sheer","Sheer drawn in pelmet",false]
 ]],
 ["Roof opening and well",true,[
   ["roof","Roof skylight",true],["shaft","Well depth",600,[0,5100,50]],
   ["skyWidth","Roof opening width",1700,[700,2450,50]],["skyLength","Roof opening length",1500,[600,2450,50]],
   ["skyGlass","Roof glass","low_e",glassChoices],["wellRho","Well reflectance",.68,[.2,.9,.01],""]
 ]],
 ["Surfaces and glare",false,[
  ["wallRho","Wall reflectance",.6,[.2,.95,.01],""],["floorRho","Floor reflectance",.32,[.1,.9,.01],""],
  ["ceiling","Ceiling height",3000,[2650,5000,50]],["plane","Workplane height",750,[0,1200,25]],
  ["screen","Target","monitor",[["monitor","Monitor"],["tv","TV screen"]]],["screenX","Screen X",1600,[250,5150,25]],
  ["azimuth","Screen facing",270,[0,360,5],"°"],["beam","Direct normal reference",78000,[0,105000,1000],"lx"],
  ["diffuse","Diffuse sky reference",14500,[0,30000,500],"lx"]
 ]]
];
const faults={month:3,hour:16.5,projection:0,glass:"clear",roof:false,wallRho:.88};
const rad=Math.PI/180,eps=1e-8;
function measurements(base,v){
 const s=structuredClone(base);
 Object.assign(s.room,{height_mm:v.ceiling,workplane_mm:v.plane,target_lux:v.targetLux,wall_reflectance:v.wallRho,floor_reflectance:v.floorRho});
 Object.assign(s.location,{month:v.month,hour:v.hour,time_basis:v.basis,latitude_deg:v.latitude,longitude_deg:v.longitude});
 s.sky.diffuse_horizontal_lux=v.diffuse;s.sky.direct_normal_lux=v.beam;
 if(!v.windowOn)s.windows=[];
 else Object.assign(s.windows[0],{face:v.face,glass:v.glass,overhang_mm:v.projection,width_mm:v.width,sheer:v.sheer});
 if(!v.roof)s.skylights=[];
 else Object.assign(s.skylights[0],{depth_mm:v.shaft,glass:v.skyGlass,bounds_mm:[2700,1900,2700+v.skyWidth,1900+v.skyLength],well_reflectance:v.wellRho});
 Object.assign(s.targets[0],{kind:v.screen,position_mm:[v.screenX,1650,1100],azimuth_deg:v.azimuth});
 return s;
}
function solarTerms(jd){
 const t=(jd-2451545)/36525,mean=((280.46646+t*(36000.76983+.0003032*t))%360)*rad;
 const anomaly=(357.52911+t*(35999.05029-.0001537*t))*rad,e=.016708634-t*(.000042037+.0000001267*t);
 const center=Math.sin(anomaly)*(1.914602-t*(.004817+.000014*t))+Math.sin(2*anomaly)*(.019993-.000101*t)+.000289*Math.sin(3*anomaly);
 const omega=(125.04-1934.136*t)*rad,longitude=mean+(center-.00569-.00478*Math.sin(omega))*rad;
 const obliquity=(23+(26+(21.448-t*(46.815+t*(.00059-.001813*t)))/60)/60+.00256*Math.cos(omega))*rad;
 const decl=Math.asin(Math.sin(obliquity)*Math.sin(longitude)),y=Math.tan(obliquity/2)**2;
 const eq=y*Math.sin(2*mean)-2*e*Math.sin(anomaly)+4*e*y*Math.sin(anomaly)*Math.cos(2*mean)-.5*y*y*Math.sin(4*mean)-1.25*e*e*Math.sin(2*anomaly);
 return [decl,4*eq/rad];
}
function position(loc,month=loc.month,hour=loc.hour){
 const jd=Date.UTC(loc.year,month-1,loc.day)/86400000+2440587.5;
 const offset=loc.longitude_deg/15,zone=loc.utc_offset_h,lat=loc.latitude_deg*rad;
 let eq=0,decl,solar=hour;
 if(loc.time_basis==="civil"){[decl,eq]=solarTerms(jd+(hour-zone)/24);solar=hour+offset-zone+eq/60;}
 else for(let i=0;i<3;i++)[decl,eq]=solarTerms(jd+(hour-offset-eq/60)/24);
 const t=(solar-12)*15*rad,east=-Math.cos(decl)*Math.sin(t);
 const north=Math.cos(lat)*Math.sin(decl)-Math.sin(lat)*Math.cos(decl)*Math.cos(t);
 const up=Math.sin(lat)*Math.sin(decl)+Math.cos(lat)*Math.cos(decl)*Math.cos(t);
 return {east,north,up,azimuth_deg:(Math.atan2(east,north)/rad+360)%360,altitude_deg:Math.asin(Math.max(-1,Math.min(1,up)))/rad,
  solar_hour:(solar+24)%24,declination_deg:decl/rad,equation_minutes:eq};
}
function area(poly){
 let sum=0;
 for(const [i,[x,y]] of poly.entries()){
  const [u,v]=poly[(i+1)%poly.length];sum+=x*v-y*u;
 }
 return Math.abs(sum)/2;
}
function clip(poly,[width,depth]){
 for(const [i,z,k] of [[0,0,1],[0,width,-1],[1,0,1],[1,depth,-1]]){
  if(!poly.length)break;
  const out=[];let a=poly.at(-1),ok=k*(a[i]-z)>=0;
  for(const b of poly){
   const next=k*(b[i]-z)>=0;
   if(next!==ok){
    const t=(z-a[i])/(b[i]-a[i]),q=a[1-i]+t*(b[1-i]-a[1-i]);
    out.push(i?[q,z]:[z,q]);
   }
   if(next)out.push(b);
   a=b;ok=next;
  }
  poly=out;
 }
 return area(poly)>eps?poly:[];
}
function patch(o,sun,z,dims){
 const [sx,sy,up]=sun;
 if(up<=eps)return [[],0];
 let polygon,fluxArea;
 if(o.face==="roof"){
  const [x,y,u,v]=o.bounds;
  const a=Math.max(x,x-sx*o.depth/up),b=Math.max(y,y-sy*o.depth/up),c=Math.min(u,u-sx*o.depth/up),d=Math.min(v,v-sy*o.depth/up);
  if(c<=a||d<=b)return [[],0];
  const dx=sx*(dims[2]-z)/up,dy=sy*(dims[2]-z)/up;
  polygon=[[a-dx,b-dy],[c-dx,b-dy],[c-dx,d-dy],[a-dx,d-dy]];
  fluxArea=up*(c-a)*(d-b);
 }else{
  const [i,k]=faces[o.face],inc=k*sun[i];
  if(inc<=eps)return [[],0];
  const top=Math.min(o.head,o.head+o.gap-o.shade*up/inc),bottom=Math.max(z,o.sill);
  if(top<=bottom)return [[],0];
  polygon=[[o.start,bottom],[o.end,bottom],[o.end,top],[o.start,top]].map(([u,h])=>{
   const [x,y]=i?[u,o.edge]:[o.edge,u];return [x-sx*(h-z)/up,y-sy*(h-z)/up];
  });
  fluxArea=inc*(top-bottom)*(o.end-o.start);
 }
 return [clip(polygon,dims),fluxArea];
}
function contains(poly,x,y){
 if(!poly.length)return false;
 let a=poly.at(-1),positive=false,negative=false;
 for(const b of poly){
  const cross=(b[0]-a[0])*(y-a[1])-(b[1]-a[1])*(x-a[0]);
  positive ||= cross>eps;negative ||= cross< -eps;
  if(positive&&negative)return false;
  a=b;
 }
 return true;
}
function verticalFactor(height,shade,gap){
 if(!shade)return (Math.PI/2+4/3)*3/(7*Math.PI);
 let total=0;
 const step=Math.PI/24;
 for(let i=0;i<12;i++){
  const beta=(i+.5)*step,tangent=shade*Math.tan(beta),scale=(1+2*Math.sin(beta))*Math.cos(beta)**2;
  for(let j=0;j<12;j++){
   const c=Math.cos((j+.5)*step);
   total+=scale*c*Math.max(0,1-Math.max(0,tangent/c-gap)/height);
  }
 }
 return total*2*step**2*3/(7*Math.PI);
}

const sum=values=>values.reduce((a,b)=>a+b,0);
function openings(s,dims){
 const result=[];
 for(const [i,w] of s.windows.entries()){
  const [axis,sign]=faces[w.face],vt=(w.vt??glazing[w.glass])*(w.sheer?.18:1);
  const f=verticalFactor(w.head_mm-w.sill_mm,w.overhang_mm,w.gap_mm);
  result.push({id:"window["+i+"]",face:w.face,vt,start:w.offset_mm,end:w.offset_mm+w.width_mm,edge:sign>0?dims[axis]:0,
   sill:w.sill_mm,head:w.head_mm,shade:w.overhang_mm,gap:w.gap_mm,efficiency:1,
   diffuseArea:vt*w.width_mm*(w.head_mm-w.sill_mm)*f});
 }
 for(const [i,o] of s.skylights.entries()){
  const [a,b,c,d]=o.bounds_mm,vt=o.vt??glazing[o.glass],wcr=5*o.depth_mm*(c-a+d-b)/((c-a)*(d-b));
  const efficiency=Math.exp(-wcr*(.16368-.144678*Math.min(.76,o.well_reflectance)));
  result.push({id:"roof["+i+"]",face:"roof",bounds:o.bounds_mm,depth:o.depth_mm,wcr,efficiency,vt,diffuseArea:vt*(c-a)*(d-b)*efficiency});
 }
 return result;
}
function factor(o,x,y,z,height){
 let a,b,c,d,plane;
 const roof=o.face==="roof";
 if(roof){
  [a,b,c,d]=o.bounds;plane=height-z;a-=x;b-=y;c-=x;d-=y;
 }else{
  const [k]=faces[o.face],u=k?x:y;
  plane=Math.abs((k?y:x)-o.edge);a=o.start-u;c=o.end-u;b=Math.max(0,o.sill-z);d=o.head-z;
  d=Math.min(d,(d+o.gap)*plane/(plane+o.shade));if(d<=b)return 0;
 }
 const nu=Math.min(24,Math.max(4,Math.ceil(2*(c-a)/plane))),nv=Math.min(24,Math.max(4,Math.ceil(2*(d-b)/plane)));
 const du=(c-a)/nu,dv=(d-b)/nv;
 let total=0;
 for(let i=0;i<nu;i++){
  const r2=plane*plane+(a+(i+.5)*du)**2;
  for(let j=0;j<nv;j++){
   const v=b+(j+.5)*dv,rr=r2+v*v,dist=Math.sqrt(rr),alt=(roof?plane:v)/dist;
   total+=(1+2*alt)*alt*plane/(rr*dist);
  }
 }
 return total*du*dv*3/(7*Math.PI)*o.vt*o.efficiency;
}
function stations(length){
 const n=Math.max(1,Math.floor(length/cellSize+.5)),start=(length-(n-1)*cellSize)/2;
 return Array.from({length:n},(_,i)=>[start+i*cellSize,n===1?length:i===0||i===n-1?start+cellSize/2:cellSize]);
}
function middle(vals,weights){
 const pairs=vals.map((v,i)=>[v,weights[i]]).sort((a,b)=>a[0]-b[0]);
 const half=sum(weights)/2;
 let total=0;
 for(const [i,[value,area]] of pairs.entries()){
  total+=area;
  if(Math.abs(total-half)<eps&&i+1<vals.length)return (value+pairs[i+1][0])/2;
  if(total>=half)return value;
 }
}
function evaluate(s){
 const {metrics:m,finish,check}=audit(),room=s.room,loc=s.location;
 const w=room.width_mm,d=room.length_mm,h=room.height_mm,dims=[w,d,h],z=room.workplane_mm;
 const albedo=Math.max(room.floor_reflectance,room.wall_reflectance,...s.skylights.map(o=>o.well_reflectance));
 const floor=Math.min(.76,room.floor_reflectance),wall=Math.min(.76,room.wall_reflectance);
 check("ALBEDO_CAP",albedo<=.76,albedo.toFixed(2),"Use measured surface reflectance at or below 0.76.",["floorRho","wallRho","wellRho"]);
 const apertures=openings(s,dims),xs=stations(w),ys=stations(d),surface=2*(w*d+h*(w+d));
 const skyBounce=sum(apertures.map(o=>o.diffuseArea))*(floor+wall)/2/surface;
 const cells=ys.flatMap(([y,dy])=>xs.map(([x,dx])=>({x_mm:x,y_mm:y,area_m2:dx*dy/1e6,daylit_hours:0,exposed_hours:0})));
 const weights=cells.map(c=>c.area_m2*1e6);
 const factors=cells.map(c=>sum(apertures.map(o=>factor(o,c.x_mm,c.y_mm,z,h))));
 function solve(sun,capture=false){
  const up=sun.up,vector=[sun.east,sun.north,up];
  const beam=up>eps?s.sky.direct_normal_lux*Math.exp(-.13*(1/Math.max(.05,up)-1)):0;
  const diffuse=up>eps?s.sky.diffuse_horizontal_lux*Math.sqrt(up):0;
  const beams=Array(cells.length).fill(0),patches=[];
  let bounced=diffuse*skyBounce;
  for(const o of apertures){
   const normal=beam*o.vt;
   const [poly,projected]=normal?patch(o,vector,0,dims):[[],0],[desk]=normal?patch(o,vector,z,dims):[[],0];
   const reached=Math.min(projected,area(poly)*Math.max(0,up));
   bounced+=normal*(reached*floor+(projected-reached)*wall)/surface;
   if(desk.length)for(let i=0;i<cells.length;i++){
    const c=cells[i];
    if(contains(desk,c.x_mm,c.y_mm))beams[i]=Math.max(beams[i],normal*up);
   }
   if(capture)patches.push({source:o.id,floor_mm:poly,workplane_mm:desk,floor_m2:area(poly)/1e6,
    workplane_m2:area(desk)/1e6,normal_lux:normal,direct_lux:normal*Math.max(0,up)});
  }
  return {diffuse,bounced,beams,patches};
 }
 const sun=position(loc),vector=[sun.east,sun.north,sun.up],live=solve(sun,true);
 const values=cells.map((c,i)=>factors[i]*live.diffuse+live.bounced+live.beams[i]),median=middle(values,weights);
 check("WORKPLANE_MEDIAN",minimum(median,room.target_lux),Math.round(median)+" lx","Check sky access, shaft depth and the selected hour.",["hour","targetLux","windowOn","roof","shaft"]);
 const targets=s.targets.map((t,i)=>{
  const [x,y,z0]=t.position_mm,angle=(t.azimuth_deg??0)*rad;
  const inc=Math.max(0,t.kind==="pillow"?sun.up:sun.east*Math.sin(angle)+sun.north*Math.cos(angle));
  let peak=0,source=null,required=null;
  for(const [j,o] of apertures.entries()){
   const [p]=patch(o,vector,z0,dims),value=inc*live.patches[j].normal_lux;
   if(value>peak&&contains(p,x,y)){
    peak=value;source=o.id;required=null;
    if(o.face!=="roof"){
     const [k,sign]=faces[o.face];
     required=Math.max(0,(o.head+o.gap-z0)*sign*vector[k]/sun.up-Math.abs(o.edge-[x,y][k]));
    }
   }
  }
  const note=source?.startsWith("roof")?"Check a roof diffuser or external shade.":
    "Test a deeper overhang, lower-VT glass or recessed sheer."+(required===null?"":" Try more than "+Math.ceil(required)+" mm.");
  check("GLARE_HOTSPOT",peak<=2500+eps,Math.round(peak)+" lx",note,source?.startsWith("roof")?["roof","shaft"]:["projection","glass","sheer"],t.kind);
  return {...t,direct_lux:peak,source,shade_depth_mm:required};
 });
 let hours=0;
 for(let month=1;month<=12;month++){
  const days=new Date(Date.UTC(loc.year,month,0)).getUTCDate();
  for(let i=8;i<18;i++){
   const r=solve(position(loc,month,i+.5));hours+=days;
   cells.forEach((cell,j)=>{
    if(factors[j]*r.diffuse+r.bounced+r.beams[j]>=300-eps)cell.daylit_hours+=days;
    if(r.beams[j]>1000+eps)cell.exposed_hours+=days;
   });
  }
 }
 cells.forEach((c,i)=>Object.assign(c,{direct_lux:live.beams[i],sky_lux:factors[i]*live.diffuse,bounce_lux:live.bounced,
  lux:values[i],daylight_factor_pct:100*(factors[i]+skyBounce)}));
 Object.assign(m,{altitude_deg:sun.altitude_deg,azimuth_deg:sun.azimuth_deg,grid_count:cells.length,workplane_mm:z,median_lux:median,
  min_lux:Math.min(...values),max_lux:Math.max(...values),bounce_lux:live.bounced,daylight_factor_pct:100*(middle(factors,weights)+skyBounce),
  sky_lux:live.diffuse,max_target_lux:Math.max(0,...targets.map(t=>t.direct_lux)),sunlit_floor_m2:sum(live.patches.map(p=>p.floor_m2)),
  sda_proxy_pct:100*sum(weights.filter((_,i)=>cells[i].daylit_hours*2>=hours))/(w*d),
  ase_proxy_pct:100*sum(weights.filter((_,i)=>cells[i].exposed_hours>250))/(w*d),
  sample_hours:hours,glare_count:targets.filter(t=>t.direct_lux>2500+eps).length});
 return finish({sun,patches:live.patches,targets,apertures,grid:{cells,columns:xs.length,rows:ys.length,spacing_mm:cellSize},xs,ys});
}
function setup(){
 const btn=element("button");btn.type="button";btn.id="saveGrid";btn.textContent="Grid JSON";
 btn.addEventListener("click",()=>{
  const {metrics,grid,sun,patches,targets}=evaluate(read());
  save(JSON.stringify({metrics,grid,sun,patches,targets},null,2)+"\n","daylight-grid.json","application/json");
 });
 $("export").after(btn);
 const area=element("details"),summary=element("summary"),wrap=element("div"),table=element("table");
 area.className="summary";summary.id="gridCaption";summary.textContent="Workplane grid · lux";
 wrap.className="scroll";wrap.tabIndex=0;wrap.setAttribute("role","region");wrap.setAttribute("aria-labelledby",summary.id);
 table.id="luxGrid";wrap.append(table);area.append(summary,wrap);$("findings").after(area);
}

function draw(d,v,s,r,has){
 const {line,text,title,box,poly,circle,path}=d,{metrics:m,grid,xs,ys,targets,apertures,sun}=r;
 const hair="#a9bbb6",gold="#893b0c",blue="#235881",clock=t=>String(Math.floor(t)).padStart(2,"0")+":"+String(Math.round(t*60)%60).padStart(2,"0");
 const lux=x=>Math.round(x).toLocaleString("en-US")+" lx";
 const bounds=[0,150,300,500,1000,2500],colors=["#23475e","#628ea0","#b1d5ce","#f2e5ac","#eeb35f","#dd7446"];
 const level=x=>bounds.reduce((l,b,i)=>x>=b?i:l,0);
 title(15,26,"01   WORKPLANE");
 text(492,26,v.plane+" mm · "+m.grid_count+" cells","end",muted,13);
 line(515,10,515,512,hair);
 const w=s.room.width_mm,h=s.room.length_mm,k=354/h,left=46,bottom=415;
 const X=x=>left+x*k,Y=y=>bottom-y*k;
 const coords=([x,y])=>[X(x),Y(y)];
 for(const [j,[y,dy]] of ys.entries())for(const [i,[x,dx]] of xs.entries()){
  const cell=grid.cells[j*xs.length+i],tone=level(cell.lux);
  const ax=X(i?x-cellSize/2:0),ay=Y(j===ys.length-1?h:y+cellSize/2);
  box(ax,ay,dx*k,dy*k,colors[tone],"#ffffff99",.7);
 }
 for(const p of r.patches){
  for(const [ring,style,lineColor] of [[p.floor_mm,"5 3",ink],[p.workplane_mm,"",gold]]){
   if(ring.length)poly([...ring,ring[0]].map(coords),lineColor,"none",2,style);
  }
 }
 box(X(0),Y(h),w*k,h*k,"none",ink,2);
 for(const o of apertures){
  if(o.face==="roof"){
   const [a,b,c,e]=o.bounds;
   box(X(a),Y(e),(c-a)*k,(e-b)*k,"none",paper,4);
   box(X(a),Y(e),(c-a)*k,(e-b)*k,"none",blue,1.6);
   for(const [x,y] of [[a,b],[c,e]])circle(X(x),Y(y),3,paper,blue);
  }else{
   const [axis]=faces[o.face],p=u=>coords(axis?[u,o.edge]:[o.edge,u]);
   line(...p(o.start),...p(o.end),paper,9);
   line(...p(o.start),...p(o.end),blue,4);
  }
 }
 for(const t of targets){
  const [x,y]=coords(t.position_mm),color=t.direct_lux>2500+eps?bad:ink;
  circle(x,y,10,paper,color,2);
  if(t.kind==="pillow")box(x-6,y-4,12,8,"none",color,1.5,{rx:2});
  else{
   const a=t.azimuth_deg*rad,dx=Math.cos(a)*6,dy=Math.sin(a)*6;
   line(x-dx,y-dy,x+dx,y+dy,color,2.5);line(x,y,x+dy,y-dx,color,1.5);
  }
  const tx=Math.max(X(0)+47,Math.min(X(w)-47,x));
  box(tx-42,y+13,84,19,paper,color,1,{rx:2});
  text(tx,y+27,lux(t.direct_lux),"middle",color,12,true);
 }
 text(254,51,"N ↑","middle",ink,13,true);
 text(25,Y(h/2)+5,"W","middle",ink,13,true);text(483,Y(h/2)+5,"E","middle",ink,13,true);
 text(46,444,"Illuminance · lx","start",muted,13);
 text(461,444,"DF "+m.daylight_factor_pct.toFixed(2)+"%","end",ink,13,true);
 bounds.forEach((b,i)=>{
  const x=46+i*69.3;
  box(x,458,69.5,14,colors[i],"none");text(x,491,(i===5?">":"")+b,"start",ink,12);
 });
 title(537,26,"02   SOLAR PATH");
 text(824,26,months[v.month-1].slice(0,3)+" 21 · "+clock(v.hour),"end",muted,13);
 const cx=680,cy=149,R=83;
 for(const distance of [R,R*2/3,R/3])circle(cx,cy,distance,"none",hair);
 line(cx-R,cy,cx+R,cy,hair);line(cx,cy-R,cx,cy+R,hair);
 for(const [label,x,y] of [["N",cx,53],["S",cx,250],["W",cx-R-16,cy+4],["E",cx+R+16,cy+4]])text(x,y,label,"middle",muted,12,true);
 function point(sol){
  const distance=R*(1-Math.max(0,sol.altitude_deg)/90),t=sol.azimuth_deg*rad;
  return [cx+distance*Math.sin(t),cy-distance*Math.cos(t)];
 }
 for(const [month,color,stroke] of [[6,blue,"4 4"],[12,"#765386","4 4"],[v.month,gold,""]]){
  const samples=Array.from({length:105},(_,i)=>position(s.location,month,5+i/8)).filter(p=>p.up>0);
  if(samples.length>1)poly(samples.map(point),color,"none",stroke?1.4:2.2,stroke);
 }
 text(538,87,"Jun","start",blue,12,true);text(538,222,"Dec","start","#765386",12,true);
 if(sun.up>0)circle(...point(sun),7,"#ffcc4f",ink,1.5);
 text(680,276,"Alt "+fmt(sun.altitude_deg)+"°  /  Az "+fmt(sun.azimuth_deg)+"°","middle",ink,14,true);
 line(537,293,824,293,hair);
 title(537,320,"03   LIGHTWELL");
 const well=apertures.find(o=>o.face==="roof");
 if(well){
  const a=604,b=756,t=343,q=365+Math.min(76,well.depth/45);
  box(552,t,a-552,12,"#dde6e3",ink);
  box(b,t,52,12,"#dde6e3",ink);
  box(a-9,t+12,9,q-t-12,"#dde6e3",ink);box(b,t+12,9,q-t-12,"#dde6e3",ink);
  line(a,t+4,b,t+4,blue,3);
  const pathColor=r.patches.find(p=>p.source===well.id).workplane_m2>0?"#ffdea2":"#d5e8ec";
  path(`M${a} ${t+7}H${b}V${q}L${b+24} 459H${a-24}L${a} ${q}Z`,"none",pathColor);
  text(680,386,well.depth+" mm","middle",ink,14,true);
  text(680,409,"WCR "+well.wcr.toFixed(1),"middle",ink,13);
  text(680,443,"η "+fmt(100*well.efficiency)+"%","middle",ink,14,true);
 }else{
  line(563,382,798,382,ink,3);text(680,420,"No roof aperture","middle",muted,14);
 }
 text(680,490,"Sky "+lux(m.sky_lux)+" · bounce "+lux(m.bounce_lux),"middle",muted,12);
 const table=$("luxGrid");table.replaceChildren();
 const header=table.createTHead().insertRow();
 for(const value of ["Y / X mm",...xs.map(([x])=>x)]){
  const th=element("th");th.scope="col";th.textContent=value;header.append(th);
 }
 const body=table.createTBody();
 for(let j=ys.length-1;j>=0;j--){
  const tr=body.insertRow(),th=element("th");th.scope="row";th.textContent=ys[j][0];tr.append(th);
  for(let i=0;i<xs.length;i++)tr.insertCell().textContent=Math.round(grid.cells[j*xs.length+i].lux);
 }
 for(const id of ["shaft","skyWidth","skyLength","skyGlass","wellRho"])$(id).disabled=!v.roof;
 for(const id of ["face","glass","width","projection","sheer"])$(id).disabled=!v.windowOn;
 const exposure="Annual proxies use 300 lx for half the sampled hours and more than 1,000 lx direct for over 250 hours.";
 return {note:"Solar time "+clock(sun.solar_hour)+" · "+(sun.up>0?m.sunlit_floor_m2.toFixed(2)+" m² sunlit floor. ":"Sun below the horizon. ")+exposure,
  readings:[["Median",lux(m.median_lux),"WORKPLANE_MEDIAN"],["Glare peak",lux(m.max_target_lux),"GLARE_HOTSPOT"],
   ["sDA proxy",fmt(m.sda_proxy_pct)+"%"],["ASE proxy",fmt(m.ase_proxy_pct)+"%"]]};
}
