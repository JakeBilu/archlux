const copy={
 heading:"Test a blocked outlet",
 info:"Runoff includes half the wind-facing wall. The normal gutter section excludes freeboard. The blue line marks demand. The overflow test closes one downpipe, reserves 20 mm to the rim and requires an independent discharge outside. The glass canopy drains separately.",
 limits:screeningNote+" Confirm the local MSMA design storm, actual outlet chart, covering, PV access and support loads. Annual energy uses the entered equivalent sun hours in the panel plane.",
 register:"Catchment and PV register",
 pass:"Both roof zones carry the study storm. The overflow, flashing, PV access and load screens pass."
};
const groups=[
 ["Cloudburst and covering",true,[
  ["rain","Rainfall intensity",250,[150,450,5],"mm/h"],
  ["wall","Wind-facing wall",28,[0,140,1],"m²"],
  ["cover","Main covering","metal_sheet",[["metal_sheet","Metal sheet"],["tile","Roof tile"],["polycarbonate","Polycarbonate"],["glass_skylight","Glazed skylight"]]],
  ["pitch","Roof pitch",6,[0,35,.5],"°"],["flashing","Abutment upstand",180,[50,300,5]]
 ]],
 ["Main gutter and outlet",true,[
  ["kind","Profile","box",[["box","Concealed box"],["eaves","External eaves"]]],
  ["width","Gutter base",300,[100,500,10]],["fall","Fall in 12 m",75,[-20,350,5]],
  ["reserve","Freeboard",90,[10,220,5]],
  ["pipes","Downpipes",1,[0,4,1],"pcs"],
  ["bore","Internal diameter",110,optionList([65,75,90,100,110,125,150,200]," mm")]
 ]],
 ["Emergency overflow",false,[
  ["weir","Provide a scupper",true],["outside","Independent discharge outside",true],
  ["opening","Weir width",450,[100,900,10]],["crest","Crest above invert",170,[80,245,5]],
  ["clear","Clear opening height",80,[10,170,5]]
 ]],
 ["PV layout · 1.5° N",false,[
  ["columns","Columns",7,[1,10,1],"modules"],["rows","Rows",3,[1,4,1],"modules"],
  ["x","West edge offset",900,[0,4500,50]],["y","Ridge offset",900,[0,3800,50]],
  ["tilt","Module tilt",12,[0,40,1],"°"],["setback","Access clearance",600,[600,1600,50]],
  ["buffer","Skylight keepout",600,[600,2000,50]],["mount","Frame and ballast",5,[0,65,1],"kg"],
  ["support","Support allowance",18,[5,40,.5],"kg/m²"],
  ["sun","Equivalent sun hours",4.3,[2,6,.1],"h/day"]
 ]]
];
const faults={rain:300,cover:"tile",flashing:95,fall:35,bore:75,opening:200,tilt:5,columns:9,x:400,mount:20};
function measurements(base,v){
 const s=structuredClone(base),z=s.catchments[0];
 s.intensity_mm_h=v.rain;
 Object.assign(z,{wind_wall_m2:v.wall,cover:v.cover,pitch_deg:v.pitch,flashing_mm:v.flashing});
 Object.assign(z.gutter,{kind:v.kind,width_mm:v.width,fall_mm:v.fall,freeboard_mm:v.reserve});
 Object.assign(z.downpipes,{diameter_mm:v.bore,count:v.pipes});
 z.overflow=v.weir?{width_mm:v.opening,crest_mm:v.crest,height_mm:v.clear,external:v.outside}:null;
 Object.assign(z.pv,{columns:v.columns,rows:v.rows,x_mm:v.x,y_mm:v.y,tilt_deg:v.tilt,setback_mm:v.setback,
  skylight_buffer_mm:v.buffer,mounting_kg:v.mount,allowance_kg_m2:v.support,plane_sun_hours_day:v.sun});
 return s;
}
function valleyGap([x,y,w,h],[a,b,c,d]){
 const dx=c-a,dy=d-b;
 let t0=0,t1=1;
 for(const [v,delta,lo,hi] of [[a,dx,x,x+w],[b,dy,y,y+h]]){
  if(!delta){if(v<lo||v>hi){t0=2;break;}continue;}
  const l=(lo-v)/delta,u=(hi-v)/delta;
  t0=Math.max(t0,Math.min(l,u));t1=Math.min(t1,Math.max(l,u));
 }
 if(t0<=t1)return 0;
 const gaps=[[a,b],[c,d]].map(([u,v])=>Math.hypot(Math.max(x-u,u-x-w,0),Math.max(y-v,v-y-h,0)));
 for(const u of [x,x+w])for(const v of [y,y+h]){
  const t=Math.min(1,Math.max(0,((u-a)*dx+(v-b)*dy)/(dx*dx+dy*dy)));
  gaps.push(Math.hypot(u-a-t*dx,v-b-t*dy));
 }
 return Math.min(...gaps);
}
function evaluate(s){
 const a=audit(),{check,checks,metrics:m}=a,catchments=[];
 check("CLOUDBURST",s.intensity_mm_h>=200,s.intensity_mm_h+" mm/h","Review the study storm of at least 200 mm/h.",["rain"]);
 for(const [i,z] of s.catchments.entries()){
  const id="R"+pad(i+1),first=checks.length,g=z.gutter,box=g.kind==="box",pipes=z.downpipes;
  const test=(code,ok,value,message,ids=[])=>check(code,ok,value,message,i?[]:ids,id);
  test("ROOF_PITCH",minimum(z.pitch_deg,pitches[z.cover]),z.pitch_deg+"°","Check the covering minimum of "+pitches[z.cover]+"°.",["cover","pitch"]);
  if(z.abutment)test("FLASHING",z.flashing_mm>=150,mm(z.flashing_mm),"Turn flashing up at least 150 mm.",["flashing"]);
  const area=z.width_mm*z.run_mm/1e6+.5*z.wind_wall_m2,q=s.intensity_mm_h*area/3600;
  const grade=g.fall_mm/g.run_mm,water=g.depth_mm-g.freeboard_mm,w=g.width_mm/1000,h=water/1000;
  const capacity=1000*w*h*(w*h/(w+2*h))**(2/3)*Math.sqrt(Math.max(0,grade))/g.manning_n;
  if(box){
   test("BOX_WIDTH",g.width_mm>=(s.use==="commercial"?300:200),mm(g.width_mm),"Check the minimum box gutter width.",["width"]);
   test("BOX_ALIGNMENT",g.straight,g.straight?"Straight":"Bend","Run directly to the sump.");
   test("GUTTER_GRADE",between(grade,1/200,1/40),ratio(grade),"Use a constant 1:200 to 1:40 fall.",["fall"]);
  }else test("GUTTER_GRADE",minimum(grade,1/500),ratio(grade),"Provide at least 1:500 fall.",["fall"]);
  test("FREEBOARD",g.freeboard_mm>=(box?50:25),mm(g.freeboard_mm),"Keep reserve above normal water level.",["reserve"]);
  test("GUTTER_FLOW",minimum(capacity,q),signed(capacity,"L/s"),"Increase section or reduce tributary area.",["width","fall","reserve","wall","rain"]);
  const bore=pipes.diameter_mm,n=pipes.count,aperture=Math.PI*(bore/2000)**2;
  const inlet=1000*.62*aperture*Math.sqrt(2*gravity*water/1000),vertical=1000*aperture*1.5,one=Math.min(inlet,vertical);
  test("OUTLET_HEAD",minimum(water,bore/2),mm(water),"Allow head for the outlet bore.",["bore","reserve"]);
  test("DOWNPIPE_FLOW",minimum(n*one,q),signed(n*one,"L/s"),"Check inlet and vertical capacity at peak flow.",["bore","pipes","reserve","rain"]);
  const o=z.overflow,blocked=box||o?Math.max(q/Math.max(n,1),q-Math.max(0,n-1)*one):0;
  let spill=0,stage=null;
  if(box)test("BOX_OVERFLOW",Boolean(o),o?"Present":"Absent","Provide a concealed box gutter overflow.",["kind","weir"]);
  if(o){
   const crest=o.crest_mm,b=o.width_mm/1000,head=Math.max(0,Math.min(o.height_mm,g.depth_mm-20-crest))/1000;
   test("SAFE_DISCHARGE",o.external,o.external?"Outside":"Blocked","Discharge to an independent external route.",["outside"]);
   test("WEIR_LEVEL",crest>=water&&crest+o.height_mm<=g.depth_mm,crest+"–"+(crest+o.height_mm)+" mm",
    "Fit the opening inside the freeboard.",["crest","clear","reserve"]);
   if(o.external){spill=1700*b*head**1.5;stage=crest+1000*(blocked/(1700*b))**(2/3);}
  }
  if(box||o)test("BLOCKED_OUTLET",minimum(spill,blocked),signed(spill,"L/s"),"Allow for one blocked outlet and 20 mm reserve.",["crest","clear","opening","weir","outside"]);
  const p=z.pv,panels=[];
  let kwp=0,load=0,energy=0,edge=null,valley=null,light=null;
  if(p){
   const u=p.module_width_mm,v=p.module_length_mm*Math.cos(p.tilt_deg*Math.PI/180);
   const dx=u+p.gap_x_mm,dy=v+p.gap_y_mm;
   for(let j=0;j<p.rows;j++)for(let i=0;i<p.columns;i++)panels.push([p.x_mm+i*dx,p.y_mm+j*dy,u,v]);
   edge=Math.min(p.x_mm,p.y_mm,z.width_mm-p.x_mm-(p.columns-1)*dx-u,z.run_mm-p.y_mm-(p.rows-1)*dy-v);
   const setback=Math.max(600,p.setback_mm),buffer=Math.max(600,p.skylight_buffer_mm);
   const ids=["rows","columns","x","y","tilt"];
   test("PV_PERIMETER",minimum(edge,setback),mm(edge),"Keep the perimeter access strip clear.",[...ids,"setback"]);
   if(z.valleys_mm.length){
    valley=Math.min(...z.valleys_mm.flatMap(l=>panels.map(rect=>valleyGap(rect,l))));
    test("PV_VALLEY",minimum(valley,setback),mm(valley),"Keep the drainage valley clear.",[...ids,"setback"]);
   }
   if(z.skylights_mm.length){
    light=Math.min(...z.skylights_mm.flatMap(([a,b,d,e])=>panels.map(([x,y])=>Math.hypot(Math.max(a-x-u,x-a-d,0),Math.max(b-y-v,y-b-e,0)))));
    test("SKYLIGHT_BUFFER",minimum(light,buffer),mm(light),"Clear the skylight and shadow buffer.",[...ids,"buffer"]);
   }
   test("SELF_WASH",minimum(p.tilt_deg,10),p.tilt_deg+"°","Allow at least 10° tilt for self-washing.",["tilt"]);
   load=(p.module_kg+p.mounting_kg)*1e6/(u*v);
   test("PV_SURCHARGE",load<=p.allowance_kg_m2+1e-9,signed(load,"kg/m²"),"Check support and ballast with the PE.",["mount","support","tilt"]);
   kwp=panels.length*p.module_w/1000;energy=kwp*p.plane_sun_hours_day*365*p.performance_ratio;
  }
  catchments.push({id,cover:z.cover,effective_m2:area,runoff_l_s:q,gutter_l_s:capacity,downpipes_l_s:n*one,orifice_l_s:inlet,vertical_l_s:vertical,
   blocked_required_l_s:blocked,overflow_l_s:spill,blocked_water_level_mm:stage,panels_mm:panels,array_kwp:kwp,load_kg_m2:load,yield_kwh_year:energy,
   edge_mm:edge,valley_mm:valley,skylight_mm:light,status:checks.slice(first).every(c=>c.ok)?"PASS":"HOLD"});
 }
 const total=key=>sum(catchments.map(c=>c[key]));
 Object.assign(m,{catchment_count:catchments.length,effective_m2:total("effective_m2"),runoff_l_s:total("runoff_l_s"),
  minimum_flow_margin_l_s:Math.min(...catchments.map(c=>Math.min(c.gutter_l_s,c.downpipes_l_s)-c.runoff_l_s)),
  module_count:sum(catchments.map(c=>c.panels_mm.length)),array_kwp:total("array_kwp"),yield_kwh_year:total("yield_kwh_year"),
  peak_load_kg_m2:Math.max(...catchments.map(c=>c.load_kg_m2))});
 return screened(a,{catchments});
}
function schedule(r){
 return [csvFields,...r.catchments.map(z=>[z.id,z.cover,...[z.effective_m2,z.runoff_l_s,z.gutter_l_s,z.downpipes_l_s,
  z.blocked_required_l_s,z.overflow_l_s].map(dec),z.panels_mm.length,...[z.array_kwp,z.load_kg_m2,z.yield_kwh_year].map(dec),z.status,r.status])];
}

function draw(d,v,s,r,has){
 const {title,text,box,line}=d,z=r.catchments[0],canopy=r.catchments[1],source=s.catchments[0],m=r.metrics;
 const W=source.width_mm,H=source.run_mm,x=19,y=61,k=409/W,grey="#b5c7c2",orange="#945721";
 title(14,26,"01   ROOF PLAN");text(426,26,"12,000 × 8,500 mm","end",muted,13);
 text(19,50,"RIDGE","start",muted,12);text(426,50,z.panels_mm.length+" MODULES","end",accent,13,true);
 box(x,y,W*k,H*k,"#f1f5f4",ink,2);
 const strip=v.setback*k;
 box(x+strip,y+strip,W*k-2*strip,H*k-2*strip,"none",good,1.4,{"stroke-dasharray":"6 4"});
 for(const [a,b,u,t] of source.skylights_mm){
  const pad=v.buffer*k;
  box(x+a*k-pad,y+b*k-pad,Math.min((u+v.buffer)*k,(W-a)*k)+pad,t*k+2*pad,"#fff1db",orange,1,{"stroke-dasharray":"3 3"});
  box(x+a*k,y+b*k,u*k,t*k,paper,orange,1.8);
  line(x+a*k,y+b*k,x+(a+u)*k,y+(b+t)*k,orange);
 }
 for(const [a,b,u,t] of source.valleys_mm)line(x+a*k,y+b*k,x+u*k,y+t*k,accent,3);
 for(const [a,b,u,t] of z.panels_mm){
  if(a>=W||b>=H)continue;
  const px=x+a*k,py=y+b*k,pw=Math.min(u,W-a)*k,ph=Math.min(t,H-b)*k;
  const clash=Math.min(a,b,W-a-u,H-b-t)<v.setback||
   source.valleys_mm.some(l=>valleyGap([a,b,u,t],l)<v.setback)||
   source.skylights_mm.some(([l,n,w,h])=>Math.hypot(Math.max(l-a-u,a-l-w,0),Math.max(n-b-t,b-n-h,0))<v.buffer);
  const c=clash?bad:accent;
  box(px,py,pw,ph,clash?"#ffded3":"#c3dce7",c,1);
  for(let j=1;j<4;j++)line(px,py+ph*j/4,px+pw,py+ph*j/4,c,.55);
  line(px+pw/2,py,px+pw/2,py+ph,c,.55);
 }
 line(x,y+H*k,x+W*k,y+H*k,has("GUTTER_FLOW","GUTTER_GRADE")?bad:accent,5);
 for(let i=0;i<v.pipes;i++)d.circle(x+W*k*(i+1)/(v.pipes+1),y+H*k,6,paper,has("DOWNPIPE_FLOW")?bad:ink,2);
 text(19,377,"EAVE  /  "+v.pipes+" × Ø"+v.bore,"start",muted,13);
 text(429,377,"Min edge "+fmt(z.edge_mm)+" mm","end",has("PV_PERIMETER")?bad:good,14,true);
 line(448,13,448,389,grey);
 title(467,26,"02   MAIN GUTTER");text(823,26,"L/s","end",muted,13);
 const charts=[["Runoff",z.runoff_l_s,null],["Channel",z.gutter_l_s,z.runoff_l_s],
  ["Outlets",z.downpipes_l_s,z.runoff_l_s],["Overflow",z.overflow_l_s,z.blocked_required_l_s]];
 const max=Math.max(...charts.map(row=>row[1])),scale=184/max;
 charts.forEach(([label,value,need],i)=>{
  const py=55+i*39,c=need===null?accent:value<need?bad:good;
  text(467,py+10,label,"start",muted,14);box(551,py-4,184,16,light,"none");
  box(551,py-4,value*scale,16,c,"none");
  if(need)line(551+need*scale,py-8,551+need*scale,py+16,accent,2.2);
  text(824,py+10,value.toFixed(2),"end",c,15,true);
 });
 line(467,213,824,213,grey);
 title(467,239,"03   FREEBOARD");
 const end=812,base=370,sx=.38,wl=base-(250-v.reserve)*sx;
 box(478,wl,145,base-wl,"#cce6f0","none");d.path("M478 275V370H623V275",ink,"none",2);
 line(478,wl,623,wl,accent,2);
 if(v.weir){
  const crest=base-v.crest*sx,clash=has("BLOCKED_OUTLET","SAFE_DISCHARGE","WEIR_LEVEL");
  line(623,crest,623,Math.max(275,crest-v.clear*sx),paper,4);
  line(623,crest,645,crest,clash?bad:orange,3);
  if(v.outside)d.arrow(628,crest-7,648,crest-7,clash?bad:orange);
 }
 text(550,264,"250 mm deep","middle",muted,12);
 text(end,261,"Spare "+v.reserve+" mm","end",has("FREEBOARD")?bad:ink,13);
 text(end,292,"Required spill","end",muted,13);
 text(end,315,z.blocked_required_l_s.toFixed(2)+" L/s","end",has("BLOCKED_OUTLET")?bad:ink,16,true);
 text(end,345,"Blocked level","end",muted,13);
 text(end,367,z.blocked_water_level_mm===null?"—":fmt(z.blocked_water_level_mm)+" mm","end",has("BLOCKED_OUTLET")?bad:good,15,true);
 line(14,396,824,396,grey);
 title(14,423,"04   SOLAR ARRAY");title(467,423,"05   GLASS CANOPY");
 text(15,453,fmt(m.peak_load_kg_m2)+" kg/m²   /   "+v.tilt+"° tilt","start",has("PV_SURCHARGE","SELF_WASH")?bad:ink,15,true);
 text(15,482,"Valley "+fmt(z.valley_mm)+" mm · Skylight "+fmt(z.skylight_mm)+" mm","start",has("PV_VALLEY","SKYLIGHT_BUFFER")?bad:ink,13);
 text(467,453,fmt(canopy.effective_m2)+" m²   /   "+canopy.runoff_l_s.toFixed(2)+" L/s","start",ink,15,true);
 text(467,482,"Separate eaves outlet · "+canopy.status,"start",canopy.status==="PASS"?good:bad,13,true);
 safetyTable(r,"Each roof drains separately. Blocked demand includes the lost tributary share.");
 return {note:"Dashed green marks the access strip. Ochre marks the skylight keepout. The blue diagonal is a valley. Off-roof portions are clipped.",
  readings:[["Runoff",m.runoff_l_s.toFixed(2)+" L/s","GUTTER_FLOW","DOWNPIPE_FLOW"],["Overflow",z.overflow_l_s.toFixed(2)+" L/s","BOX_OVERFLOW","BLOCKED_OUTLET"],
   ["Array",m.array_kwp.toFixed(2)+" kWp","PV_PERIMETER","PV_VALLEY","SKYLIGHT_BUFFER"],["Yearly proxy",Math.round(m.yield_kwh_year)+" kWh","SELF_WASH"]]};
}
