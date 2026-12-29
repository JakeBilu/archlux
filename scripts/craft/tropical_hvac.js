const copy={
 heading:"Read the cooling balance",
 info:"The design hour uses local solar time. Direct sun changes with orientation, latitude and overhang geometry. The shaded pane still admits diffuse heat. The blue portion of the load represents moisture removal.",
 limits:"This is a steady design-hour screen. Check hourly peaks, ventilation, rated sensible and latent performance, pipe charge and permitted discharge against local requirements and the installation manual.",
 pass:"The selected capacity, air throw, refrigerant run and gravity drain pass the project checks."
};
const groups=[
 ["Sun and glass",true,[
   ["face","Main window","W",orientations.map((o,i)=>[o,["North","North-east","East","South-east","South","South-west","West","North-west"][i]])],
   ["glass","Glazing","solar_laminated",[["clear_6mm","Single clear · 6 mm"],["tinted","Tinted"],["low_e_double","Double Low-E"],["solar_laminated","Laminated solar control"]]],
   ["custom","Override SHGC",false],["shgc","Rated SHGC",.35,[.1,.95,.01],""],
   ["projection","Overhang projection",900,[0,2800,25]],["window","Glazing width",3200,[1200,4100,50]],
   ["hour","Solar hour",15.5,[7,18,.25],"h"],["latitude","Latitude",3,[1,5,.1],"°N"],
   ["day","Day of year",105,[1,365,1],""]
 ]],
 ["Air conditioner",true,[
   ["style","Indoor unit","wall_split",[["wall_split","Wall split"],["cassette","Four-way cassette"]]],
   ["hp","Nominal unit",2,Object.keys(capacity).map(Number).sort((a,b)=>a-b).map(x=>[x,x.toFixed(1)+" HP · "+capacity[x].toLocaleString("en-US")+" BTU/h"])],
   ["inverter","Inverter compressor",true],["dry","Dedicated dehumidification",false],
   ["yaw","Supply yaw",0,[-90,180,1],"°"],["down","Downward tilt",16,[0,60,1],"°"],
   ["reach","Supply throw",4700,[1500,7000,50]],
   ["target","Occupied target","pillow",[["pillow","Bed pillow"],["gas_hob","Gas hob"],["dining_flame","Table flame"]]],
   ["targetY","Target Y",3650,[500,3900,25]],["fan","Blade height",2750,[2200,2800,25]]
 ]],
 ["Room and people",false,[
   ["use","Activity","bedroom",[["bedroom","Bedroom"],["living","Living room"],["dining","Dining"],["office","Office"],["training","Training room"],["wet_kitchen","Wet kitchen"]]],
   ["width","Room width",5400,[4800,8500,50]],["depth","Room length",4600,[4200,7600,50]],["height","Ceiling",3000,[2800,4800,50]],
   ["roof","Exposed roof",true],["occupants","Occupants",2,[0,28,1],""],["equipment","Equipment",230,[0,2700,10],"W"],
   ["lighting","Lighting",130,[0,900,10],"W"],["cooking","Cooking sensible heat",0,[0,4200,50],"W"],
   ["moisture","Process moisture",0,[0,2.5,.05],"kg/h"]
 ]],
 ["Design conditions",false,[
   ["outTemp","Outdoor temperature",34,[28,42,.5],"°C"],["inTemp","Indoor set point",24,[19,27,.5],"°C"],
   ["outRH","Outdoor humidity",70,[30,95,1],"%"],["inRH","Indoor humidity",55,[40,70,1],"%"],
   ["fresh","Outdoor air",10,[0,155,1],"L/s"],["ach","Infiltration",.45,[0,2,.05],"ACH"],
   ["reserve","Design allowance",5,[0,25,1],"%"]
 ]],
 ["Copper and gravity drain",false,[
   ["run","Copper length",12,[2,35,.5],"m"],["charged","Pre-charge limit",15,[15,25,1],"m"],
   ["confirmed","Extra charge verified",false],["first","Fall over 2,000 mm",30,[-15,70,1]],
   ["second","Fall over 2,400 mm",30,[-15,70,1]],["outlet","Outlet type","bathroom_trap",[["bathroom_trap","Bathroom trap"],["rainwater_downpipe","Approved downpipe"]]],
   ["connected","Outlet connection confirmed",true],["insulation","Concealed pipe insulated",true]
 ]]
];
const faults={face:"W",glass:"clear_6mm",projection:0,hp:1,down:18,targetY:1700,yaw:0,first:0,insulation:false,run:23,occupants:6};
function measurements(base,v){
 const s=structuredClone(base),a=s.facades[0],p=a.windows[0],cassette=v.style==="cassette";
 Object.assign(s.room,{width_mm:v.width,length_mm:v.depth,height_mm:v.height,use:v.use,top_floor:v.roof});
 Object.assign(s.design,{solar_hour:v.hour,latitude_deg:v.latitude,day_of_year:v.day,outdoor_c:v.outTemp,indoor_c:v.inTemp,
   outdoor_rh_pct:v.outRH,indoor_rh_pct:v.inRH,fresh_air_l_s:v.fresh,infiltration_ach:v.ach,allowance_pct:v.reserve});
 Object.assign(a,{orientation:v.face,wall_width_mm:v.depth});s.facades[1].wall_width_mm=v.width;
 Object.assign(p,{width_mm:v.window,glass:v.glass,overhang_mm:v.projection});
 if(v.custom)p.shgc=v.shgc;
 Object.assign(s.heat_gains,{occupants:v.occupants,equipment_w:v.equipment,lighting_w:v.lighting,cooking_w:v.cooking,moisture_kg_h:v.moisture});
 Object.assign(s.unit,{style:v.style,hp:v.hp,inverter:v.inverter,dehumidification:v.dry,x_mm:cassette?v.width/2:200,
   y_mm:cassette?v.depth/2:1700,z_mm:cassette?v.height:2550,yaw_deg:v.yaw,down_deg:v.down,throw_mm:v.reach,
   width_mm:cassette?840:900,depth_mm:cassette?840:300,body_mm:cassette?280:260});
 Object.assign(s.targets[0],{kind:v.target,y_mm:v.targetY,z_mm:v.target==="pillow"?700:920});
 s.targets[1].z_mm=v.fan;
 s.refrigerant={run_m:v.run,precharge_m:v.charged,additional_charge_confirmed:v.confirmed};
 s.drain.route_mm[1][2]=2500-v.first;s.drain.route_mm[2][2]=2500-v.first-v.second;
 if(cassette){
   // Keep the two measured leg lengths and the outlet elevations in the moving study.
   const [x,y,z]=s.drain.route_mm[0],dx=s.unit.x_mm-x,dy=s.unit.y_mm-y,dz=s.unit.z_mm-50-z;
   for(const [i,station] of s.drain.route_mm.entries()){
     station[0]+=dx;station[1]+=dy;if(i<3)station[2]+=dz;
   }
   for(const outlet of s.drain.outlets){outlet.point_mm[0]+=dx;outlet.point_mm[1]+=dy;}
 }
 s.drain.insulated=v.insulation;
 s.drain.outlets[0].kind=v.outlet;
 if(!v.connected)s.drain.route_mm[3][2]+=100;
 return s;
}
const rad=Math.PI/180;
function humidity(t,rh){
 const v=rh/100*.61094*Math.exp(17.625*t/(243.04+t));
 return .62198*v/(101.325-v);
}
function evaluate(s){
 const {metrics:m,warnings,check,finish}=audit(),r=s.room,d=s.design,i=s.heat_gains,u=s.unit;
 const dt=d.outdoor_c-d.indoor_c,lat=d.latitude_deg*rad,h=(d.solar_hour-12)*15*rad;
 const dec=23.45*rad*Math.sin(2*Math.PI*(284+d.day_of_year)/365);
 const east=-Math.cos(dec)*Math.sin(h);
 const north=Math.cos(lat)*Math.sin(dec)-Math.sin(lat)*Math.cos(dec)*Math.cos(h);
 const up=Math.sin(lat)*Math.sin(dec)+Math.cos(lat)*Math.cos(dec)*Math.cos(h);
 m.area_m2=r.width_mm*r.length_mm/1e6;m.volume_m3=m.area_m2*r.height_mm/1000;
 m.roof_w=r.top_floor?m.area_m2*r.roof_u*(dt+r.roof_extra_k):0;
 Object.assign(m,{glazing_m2:0,glass_conduction_w:0,solar_w:0,wall_w:0,solar_altitude_deg:Math.asin(Math.max(-1,Math.min(1,up)))/rad});
 const panes=[];
 for(const wall of s.facades){
   const az=orientations.indexOf(wall.orientation)*Math.PI/4;
   const direct=up>0?Math.max(0,east*Math.sin(az)+north*Math.cos(az)):0,sky=up>0?d.diffuse_vertical_w_m2:0;
   let opaque=wall.wall_width_mm*r.height_mm/1e6;
   for(const pane of wall.windows){
     const shgc=pane.shgc??glassData[pane.glass][0],U=pane.u_w_m2k??glassData[pane.glass][1];
     const shade=direct>1e-9?Math.min(1,Math.max(0,(pane.overhang_mm*up/direct-pane.gap_mm)/pane.height_mm)):0;
     const flux=sky+d.direct_normal_w_m2*direct*(1-shade),area=pane.width_mm*pane.height_mm/1e6;
     opaque-=area;m.glazing_m2+=area;m.glass_conduction_w+=area*U*dt;m.solar_w+=area*shgc*flux;
     panes.push({shgc,shade,flux,direct});
   }
   m.wall_w+=Math.max(0,opaque)*r.wall_u*(dt+.45*(sky+d.direct_normal_w_m2*direct)/20);
 }
 const outside=humidity(d.outdoor_c,d.outdoor_rh_pct),inside=humidity(d.indoor_c,d.indoor_rh_pct);
 const flow=d.fresh_air_l_s/1000+m.volume_m3*d.infiltration_ach/3600;
 m.fresh_and_infiltration_l_s=flow*1000;m.outdoor_ratio_g_kg=outside*1000;m.indoor_ratio_g_kg=inside*1000;
 m.air_sensible_w=1.18*1006*flow*dt;m.air_latent_w=1.18*2501000*flow*Math.max(0,outside-inside);
 m.people_sensible_w=i.occupants*people[r.use][0];m.people_latent_w=i.occupants*people[r.use][1];
 m.process_latent_w=i.moisture_kg_h*2501000/3600;
 for(const key of ["equipment_w","lighting_w","cooking_w"])m[key]=i[key];
 m.sensible_w=m.roof_w+m.wall_w+m.solar_w+m.glass_conduction_w+m.air_sensible_w+m.people_sensible_w+m.equipment_w+m.lighting_w+m.cooking_w;
 m.latent_w=m.people_latent_w+m.air_latent_w+m.process_latent_w;
 const total=m.sensible_w+m.latent_w,peak=total*(1+d.allowance_pct/100);
 m.sensible_ratio=m.sensible_w/total;m.load_kw=peak/1000;m.load_btu_h=peak*conversion;
 m.condensate_l_h=m.latent_w*3600/2501000;
 m.capacity_btu_h=u.rated_btu_h??capacity[u.hp];const ratio=m.capacity_ratio=m.capacity_btu_h/m.load_btu_h;
 m.recommended_hp=Object.keys(capacity).map(Number).sort((a,b)=>a-b).find(h=>capacity[h]>=m.load_btu_h-1e-8)??null;
 check("UNDERSIZED",minimum(ratio,.9),fmt(100*ratio)+"%","Supply at least 90% of the design load.",["hp"]);
 check("SHORT_CYCLING",ratio<=1.35+1e-9||u.inverter||u.dehumidification,fmt(100*ratio)+"%",
   "Reduce fixed-speed capacity or verify dehumidification.",["hp","inverter","dry"]);
 if(m.recommended_hp===null)warnings.push("Review a zoned system. The load exceeds the sample single-unit classes.");
 if(ratio>1.35+1e-9&&(u.inverter||u.dehumidification))warnings.push("Verify minimum modulation and moisture removal at part load.");
 const jets=Array.from({length:u.style==="cassette"?4:1},(_,j)=>u.yaw_deg+90*j);
 if(u.style==="cassette"){
   const spare=Math.min(Math.min(u.x_mm,r.width_mm-u.x_mm)-u.width_mm/2,Math.min(u.y_mm,r.length_mm-u.y_mm)-u.depth_mm/2);
   check("CASSETTE_FIT",minimum(spare,0),mm(spare),"Keep the cassette inside the ceiling.",["style"]);
 }
 const contacts=s.targets.map((t,i)=>{
   const hits=jets.filter(yaw=>throwHits(u,t,yaw)),fan=t.kind==="fan",pillow=t.kind==="pillow";
   check(fan?"FAN_TURBULENCE":pillow?"PILLOW_DRAFT":"FLAME_THROW",!hits.length,hits.length+" outlets",
      "Redirect the throw clear of the "+(fan?"swept fan disc.":pillow?"pillow.":"flame."),["yaw","down","reach",fan?"fan":"targetY"],t.kind);
   return hits;
 });
 m.throw_contacts=contacts.filter(h=>h.length).length;
 const pipe=s.refrigerant,drain=s.drain;
 m.precharge_margin_m=pipe.precharge_m-pipe.run_m;
 check("REFRIGERANT_CHARGE",m.precharge_margin_m>=0||pipe.additional_charge_confirmed,pipe.run_m+" m",
  "Verify the additional charge and line limits.",["run","charged","confirmed"]);
 if(m.precharge_margin_m<0&&pipe.additional_charge_confirmed)warnings.push("Retain a record of the additional refrigerant charge.");
 check("DRAIN_INSULATION",drain.insulated,drain.insulated?"Insulated":"Exposed PVC","Insulate the concealed drain against sweating.",["insulation"]);
 const points=drain.route_mm;
 const selected=drain.outlets[drain.destination];
 const aligned=Math.hypot(...points.at(-1).map((p,i)=>p-selected.point_mm[i]))<=.1;
 check("DRAIN_OUTLET",aligned,aligned?selected.kind:"Unconnected","Connect to an approved outlet.",["connected"]);
 m.drain_run_mm=0;m.drain_fall_mm=points[0][2]-points.at(-1)[2];m.drain_margin_mm=Infinity;
 const segments=[];
 for(let j=1;j<points.length;j++){
   const [x,y,z]=points[j-1],[a,b,c]=points[j],run=Math.hypot(a-x,b-y),fall=z-c;
   const ok=fall>0&&fall>=run/100-1e-9;
   m.drain_run_mm+=run;m.drain_margin_mm=Math.min(m.drain_margin_mm,fall-run/100);
   check("DRAIN_FALL",ok,mm(fall),"Keep every run falling towards the outlet at 1:100 or steeper.",
     [j===1?"first":"second"],"Leg "+j);
   segments.push({ok,fall,run});
 }
 return finish({panes,east,north,up,jets,contacts,segments});
}

function draw(d,v,s,r,has){
 const {title,box,text,line,circle,poly,arrow,dim,vdim}=d,m=r.metrics,u=s.unit,g=r.panes[0];
 const green="#0c7357",sun="#a55d0f",blue="#195b85",hair="#becfc9",hot="#ffdece";
 title(14,26,"01   SUPPLY PLAN");
 text(422,26,m.area_m2.toFixed(2)+" m²","end",muted,13);
 line(436,12,436,352,hair);
 const k=Math.min(331/v.width,220/v.depth),x=218-v.width*k/2,y=197-v.depth*k/2;
 const P=(a,b)=>[x+a*k,y+(v.depth-b)*k];
 box(x,y,k*v.width,k*v.depth,"#f6f8f7",ink,1.6);
 dim(x,x+k*v.width,y-13,fmt(v.width));vdim(x-12,y,y+k*v.depth,fmt(v.depth));
 const source=P(u.x_mm,u.y_mm);
 const clipped=t=>{
    const a=Math.cos(t),b=Math.sin(t);
    const mx=(a>0?v.width-u.x_mm:-u.x_mm)/a,my=(b>0?v.depth-u.y_mm:-u.y_mm)/b;
    const len=Math.min(v.reach,Math.abs(a)<1e-7?Infinity:mx,Math.abs(b)<1e-7?Infinity:my);
    return P(u.x_mm+len*a,u.y_mm+len*b);
 };
 for(const yaw of r.jets){
   const hit=r.contacts.some(angles=>angles.includes(yaw)),color=hit?bad:accent;
   const arc=Array.from({length:41},(_,i)=>clipped((yaw+(i/40-.5)*u.spread_deg)*rad));
   poly([source,...arc,source],color,hit?"#ffb49188":"#86c9da55",1.25);
   const point=clipped(yaw*rad);arrow(...source,...point,color);
 }
 for(const [i,o] of s.targets.entries()){
   const [cx,cy]=P(o.x_mm,o.y_mm),col=r.contacts[i].length?bad:ink,rr=o.radius_mm*k;
   if(o.kind==="fan"){
     circle(cx,cy,rr,"#ffffffaa",col,1.4).setAttribute("stroke-dasharray",dash);
     for(let j=0;j<3;j++){
       const t=j*2*Math.PI/3+.5;
       const blades=[[0,0],[.9,0],[.9,.22],[.15,.15]].map(([a,b])=>[cx+rr*(a*Math.cos(t)-b*Math.sin(t)),cy+rr*(a*Math.sin(t)+b*Math.cos(t))]);
       poly(blades,col,col);
     }
     circle(cx,cy,4,paper,col,1);
   }else{
     circle(cx,cy,rr,r.contacts[i].length?hot:"#fff",col,1.6);
     if(o.kind==="pillow")box(cx-rr*.65,cy-rr*.39,rr*1.3,rr*.78,"none",col,1.4,{rx:4});
     else poly([[cx,cy-rr*.65],[cx+rr*.48,cy+2],[cx,cy+rr*.6],[cx-rr*.45,cy+3]],col,"#edb266");
   }
 }
 const [cx,cy]=source;
 if(v.style==="cassette"){
   const h=u.width_mm*k;
   box(cx-h/2,cy-h/2,h,h,paper,accent,1.6);box(cx-h*.28,cy-h*.28,h*.56,h*.56,"#9fced4",accent);
 }else box(cx-5,cy-22,10,44,accent,ink);
 const label={pillow:"Pillow",gas_hob:"Hob",dining_flame:"Flame"}[v.target];
 text(218,336,label+" Z "+s.targets[0].z_mm+" · fan Z "+v.fan,"middle",m.throw_contacts?bad:muted,13,true);
 title(454,26,"02   SOLAR GAIN");
 const at=orientations.indexOf(v.face)*Math.PI/4;
 const C=[520,110],vec=(t,len)=>[C[0]+len*Math.sin(t),C[1]-len*Math.cos(t)];
 circle(...C,50,"#f7faf9",hair,1.4);
 for(let j=0;j<8;j++)line(...vec(j*Math.PI/4,45),...vec(j*Math.PI/4,50),muted);
 text(520,53,"N","middle",ink,12,true);
 const az=Math.atan2(r.east,r.north);
 if(r.up>0){line(...C,...vec(az,45),sun,1.2,dash);circle(...vec(az,45),7,"#ffc655",sun,1);}
 const wall=vec(at,21);
 line(wall[0]-19*Math.cos(at),wall[1]-19*Math.sin(at),wall[0]+19*Math.cos(at),wall[1]+19*Math.sin(at),accent,5);
 text(C[0],C[1]+4,v.face,"middle",ink,13,true);
 text(600,68,"SHGC "+g.shgc.toFixed(2),"start",accent,16,true);
 text(600,94,"Shade "+fmt(g.shade*100)+"%","start",ink,14);
 text(600,119,fmt(g.flux)+" W/m² incident","start",muted,13);
 text(600,144,"Sun "+fmt(m.solar_altitude_deg)+"°","start",muted,13);
 line(452,178,826,178,hair);title(454,205,"03   LOAD BALANCE");
 const total=m.sensible_w+m.latent_w,scale=366/total;
 let X=455;
 const entries=[["Glass solar",m.solar_w,"#c78232"],["Other sensible",m.sensible_w-m.solar_w,"#759c92"],["Latent",m.latent_w,blue]];
 for(const [i,[name,w,col]] of entries.entries()){
   box(X,221,w*scale,18,col,"none");X+=w*scale;
   box(455,255+i*24,9,9,col,"none");
   text(476,264+i*24,name,"start",ink,13);
   text(820,264+i*24,fmt(w)+" W","end",ink,14,true);
 }
 text(455,340,"Design allowance "+v.reserve+"%","start",muted,13);
 text(820,340,m.load_kw.toFixed(2)+" kW","end",accent,15,true);
 line(13,359,826,359,hair);
 title(14,383,"04   CONDENSATE FALL");
 text(824,383,"Copper "+fmt(v.run)+" / "+fmt(v.charged)+" m","end",has("REFRIGERANT_CHARGE")?bad:muted,13,true);
 const heights=[0,v.first,v.first+v.second],min=Math.min(...heights),max=Math.max(...heights);
 const Z=z=>426+54*(z-min)/Math.max(70,max-min),xx=[44,341,698];
 for(const [j,leg] of r.segments.slice(0,2).entries()){
   const a=xx[j],b=xx[j+1],h1=Z(heights[j]),h2=Z(heights[j+1]),col=leg.ok?green:bad;
   line(a,h1,b,h2,v.insulation?"#c1d0ce":hot,10);
   line(a,h1,b,h2,col,2.5);
   text((a+b)/2,411,fmt(leg.fall)+" / "+fmt(leg.run/100)+" mm","middle",col,14,true);
   text((a+b)/2,510,leg.run+" run · "+ratio(leg.fall/leg.run),"middle",col,13);
 }
 const z=Z(heights[2]);
 line(698,z,698,493,has("DRAIN_OUTLET")?bad:green,2.5);
 for(const [i,pos] of xx.entries())circle(pos,Z(heights[i]),5,paper,ink,1.5);
 box(685,493,26,11,has("DRAIN_OUTLET")?hot:light,ink);
 text(724,482,v.outlet==="bathroom_trap"?"Trap":"Downpipe","start",muted,13);
 text(724,504,v.connected?"Linked":"Open","start",v.connected?good:bad,13,true);
 $("shgc").disabled=!v.custom;
 const suggest=m.recommended_hp===null?"Zone review":m.recommended_hp.toFixed(1)+" HP";
 return {note:"The throw footprint is in plan. Contacts include vertical spread. Drain labels compare measured and required fall. Section height is exaggerated. Estimated moisture removal "+m.condensate_l_h.toFixed(2)+" L/h.",
 readings:[["Load · BTU/h",Math.round(m.load_btu_h).toLocaleString("en-US"),"UNDERSIZED"],["First class ≥ load",suggest],
           ["Unit / load",fmt(100*m.capacity_ratio)+"%","UNDERSIZED","SHORT_CYCLING"],["Drain spare",mm(m.drain_margin_mm),"DRAIN_FALL","DRAIN_INSULATION","DRAIN_OUTLET"]]};
}

function setup(){
 function sync(){
   if(!$("custom").checked)$("shgc").value=glassData[$("glass").value][0];
   queue();
 }
 for(const id of ["glass","custom"])$(id).addEventListener("input",sync);
 $("stress").addEventListener("click",sync);
}
