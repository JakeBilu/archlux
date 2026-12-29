const copy={
 heading:"Check the whole pitch",
 info:"The red or green vertical marks the smallest clearance under the slab, beam or upper ceiling. Move the probe independently to read any other part of the stair. The gate checks both ends of each overlap with the pitch line.",
 limits:"These are project limits. Malaysia’s amended model by-laws 106–108 use a 275 mm minimum going and an 825–900 mm nosing handrail. Verify the state gazette, glass retention, wind actions, drainage and member design with the responsible professionals.",
 pass:"The measured stair, guard and sliding system meet the selected project checks. Confirm the applicable local requirements separately."
};
const groups=[
 ["Stair and soffits",true,[
  ["rise","Typical riser",170,[140,200,1]],["going","Typical going",280,[220,360,1]],
  ["count","Risers per flight",12,[8,20,1],""],["rail","Nosing handrail",900,[800,1080,5]],
  ["beam","Beam underside",3300,[2400,4100,10]],["start","Beam start",1300,[200,2300,10]],
  ["breadth","Beam width",240,[20,540,10]],["tilt","Beam end level change",0,[-200,200,5]],
  ["probe","Section probe",23,[0,100,1],"%"]
 ]],
 ["Step deviations",false,[
  ["riseDelta","Third riser adjustment",0,[-12,12,1]],["goingDelta","Third going adjustment",0,[-12,12,1]],
  ["slab","Lower slab underside",3200,[2300,4400,10]],["ceiling","Upper ceiling",4650,[3800,6500,10]]
 ]],
 ["Balustrade",true,[
  ["edge","Guard location","balcony",[["balcony","Balcony"],["void","Internal void"]]],
  ["fall","Fall height",3100,[400,5000,50]],["height","Guard height",1100,[800,1300,5]],
  ["gap","Panel opening",85,[40,180,1]],["glass","Guard type","tempered_laminated",[["tempered_laminated","Tempered laminated"],["monolithic_toughened","Monolithic toughened"],["annealed_laminated","Annealed laminated"]]],
  ["layer","Interlayer","SGP",[["SGP","SGP"],["PVB","PVB"],["none","No interlayer"]]],
  ["glassT","Overall glass thickness",13.52,[[10.76,"10.76 mm"],[12.76,"12.76 mm"],[13.52,"13.52 mm"],[17.52,"17.52 mm"]]]
 ]],
 ["Sliding door and wind",true,[
  ["exposed","Exposed exterior",true],
  ["profile","System","heavy_exterior",[["heavy_exterior","Heavy exterior aluminium"],["ultra-slim interior partition","Ultra-slim interior partition"]]],
  ["laminated","Laminated door glass",true],["span","Mullion span",2600,[1900,3700,25]],
  ["width","Tributary width",1200,[600,2100,25]],["ix","Section Ix",145,[15,350,1],"cm⁴"],
  ["wind","Wind pressure",1,[.5,1.5,.01],"kPa"]
 ]],
 ["Weather sill",false,[
  ["seal","Weather seals",true],["rebate","Rebated sill",true],["weep","Drainage path open",true],
  ["bar","Water bar above datum",45,[0,90,1]],["invert","Drain invert",10,[0,40,1]],["target","Required head",25,[10,45,1]]
 ]]
];
const faults={going:245,rise:184,beam:2890,riseDelta:7,height:940,gap:120,glass:"monolithic_toughened",layer:"none",
              profile:"ultra-slim interior partition",ix:48,bar:20,weep:false};
function measurements(base,v){
 const s=structuredClone(base),a=s.stair,b=s.barrier,d=s.door,f=a.flights[0];
 f.risers_mm=Array(v.count).fill(v.rise);f.risers_mm[2]+=v.riseDelta;
 f.goings_mm=Array(v.count-1).fill(v.going);f.goings_mm[2]+=v.goingDelta;
 a.handrail_mm=v.rail;a.ceiling_mm=v.ceiling;
 Object.assign(a.soffits[0],{end_mm:v.start,z_start_mm:v.slab,z_end_mm:v.slab});
 Object.assign(a.soffits[1],{start_mm:v.start,end_mm:v.start+v.breadth,z_start_mm:v.beam,z_end_mm:v.beam+v.tilt});
 Object.assign(b,{location:v.edge,fall_mm:v.fall,height_mm:v.height,gaps_mm:[75,v.gap,40],glass:v.glass,interlayer:v.layer,thickness_mm:v.glassT});
 Object.assign(d,{profile:v.profile,exposed:v.exposed,laminated:v.laminated,span_mm:v.span,tributary_width_mm:v.width,
   pressure_kpa:v.wind,ix_mm4:v.ix*10000,weather_sealed:v.seal,rebated_sill:v.rebate,weep_open:v.weep,
   water_bar_mm:v.bar,drain_invert_mm:v.invert,required_head_mm:v.target});
 return s;
}
function evaluate(s){
 const {check,metrics:m,warnings,finish}=audit(),a=s.stair,f=a.flights[0],b=s.barrier,d=s.door;
 const r=f.risers_mm,g=f.goings_mm,strides=[],points=[];
 let x=0,z=0;
 for(const [i,rise] of r.entries()){
   if(i){x+=g[i-1];strides.push(2*r[i-1]+g[i-1],2*rise+g[i-1]);}
   z+=rise;points.push([x,z]);
 }
 x+=f.landing_mm;points.push([x,z]);
 m.max_riser_mm=Math.max(...r);m.min_going_mm=Math.min(...g);
 m.min_stride_mm=Math.min(...strides);m.max_stride_mm=Math.max(...strides);
 m.rise_spread_mm=m.max_riser_mm-Math.min(...r);m.going_spread_mm=Math.max(...g)-m.min_going_mm;
 m.total_rise_mm=z;m.developed_run_mm=x;
 check("FLIGHT_RISERS",r.length<=16,r.length,"Allow no more than 16 risers per flight.",["count"]);
 check("RISER",m.max_riser_mm<=180,mm(m.max_riser_mm),"Limit the highest riser to 180 mm.",["rise","riseDelta"]);
 check("GOING",minimum(m.min_going_mm,255),mm(m.min_going_mm),"Use a going of at least 255 mm for this project.",["going","goingDelta"]);
 check("STRIDE",m.min_stride_mm>=550&&m.max_stride_mm<=700,m.min_stride_mm+"–"+m.max_stride_mm+" mm",
   "Keep 2R + G between 550 and 700 mm.",["rise","going"]);
 check("RISE_SPREAD",m.rise_spread_mm<=3,mm(m.rise_spread_mm),"Keep the full riser spread within 3 mm.",["riseDelta"]);
 check("GOING_SPREAD",m.going_spread_mm<=3,mm(m.going_spread_mm),"Keep the full going spread within 3 mm.",["goingDelta"]);
 check("HANDRAIL",between(a.handrail_mm,900,1000),mm(a.handrail_mm),"Use the 900–1,000 mm project handrail range.",["rail"]);
 if(m.min_going_mm<275||!between(a.handrail_mm,825,900)||m.rise_spread_mm||m.going_spread_mm||z>4250){
    warnings.push("Check the state gazette. The amended UBBL model uses a 275 mm going, uniform dimensions and an 825–900 mm nosing rail.");
 }
 const surfaces=[{kind:"ceiling",start_mm:0,end_mm:x,z_start_mm:a.ceiling_mm,z_end_mm:a.ceiling_mm},...a.soffits];
 const floor=u=>{
   const i=points.findIndex(p=>p[0]>=u);
   if(i<=0)return i===0?points[0][1]:z;
   const [a,h]=points[i-1],[b,k]=points[i];
   return h+(k-h)*(u-a)/(b-a);
 };
 const top=(u,t)=>t.z_start_mm+(t.z_end_mm-t.z_start_mm)*(u-t.start_mm)/(t.end_mm-t.start_mm);
 const clearance=u=>Math.min(...surfaces.filter(t=>u>=t.start_mm&&u<=t.end_mm).map(t=>top(u,t)))-floor(u);
 let worst={gap:Infinity};
 for(const t of surfaces){
   let local=Infinity;
   for(const u of [t.start_mm,Math.min(x,t.end_mm),...points.map(p=>p[0])]){
     if(u<t.start_mm||u>t.end_mm||u>x)continue;
     const gap=top(u,t)-floor(u);
     local=Math.min(local,gap);
     if(gap<worst.gap || gap===worst.gap&&u<worst.u)worst={gap,u,top:top(u,t),floor:floor(u),kind:t.kind};
   }
   check("HEADROOM",minimum(local,2000),mm(local),"Maintain 2,000 mm above the pitch and landing.",
     t.kind==="beam"?["beam","start","tilt"]:t.kind==="slab"?["slab","start"]:["ceiling","count"],t.kind);
 }
 m.headroom_mm=worst.gap;m.headroom_x_mm=worst.u;m.comfort_margin_mm=worst.gap-2150;
 if(m.headroom_mm<2150)warnings.push("Clearance is below the preferred 2,150 mm headroom.");
 m.required_barrier_mm=b.location==="balcony"?1100:1000;m.largest_gap_mm=Math.max(...b.gaps_mm);m.glass_thickness_mm=b.thickness_mm;
 check("BARRIER_HEIGHT",minimum(b.height_mm,m.required_barrier_mm),mm(b.height_mm),"Retain "+m.required_barrier_mm+" mm above finished floor.",["height","edge"]);
 check("SPHERE_GAP",m.largest_gap_mm<=100,mm(m.largest_gap_mm),"Keep the largest opening within 100 mm.",["gap"]);
 if(b.fall_mm>=600)check("LAMINATED_GUARD",b.glass==="tempered_laminated"&&b.interlayer!=="none",b.interlayer,
  "Use tempered laminated glass with a PVB or SGP interlayer.",["glass","layer"]);
 const q=m.line_load_n_per_mm=d.pressure_kpa*d.tributary_width_mm/1000;
 const coefficient=5*q*d.span_mm**4/(384*69000);
 m.deflection_mm=coefficient/d.ix_mm4;m.allowable_mm=d.span_mm/(d.laminated?240:175);
 m.required_ix_mm4=coefficient/m.allowable_mm;m.deflection_margin_mm=m.allowable_mm-m.deflection_mm;
 m.water_head_mm=d.water_bar_mm-d.drain_invert_mm;
 if(d.exposed){
   check("EXTERIOR_PROFILE",d.profile==="heavy_exterior",d.profile,"Use a weather-rated exterior sliding system.",["profile"]);
   check("WIND_PRESSURE",between(d.pressure_kpa,.75,1.2),d.pressure_kpa+" kPa","Review the 0.75–1.20 kPa project pressure band.",["wind"]);
   check("MULLION_DEFLECTION",minimum(m.deflection_margin_mm,0),m.deflection_mm.toFixed(2)+" mm",
     "Increase section Ix or reduce the span or tributary width.",["ix","span","width","wind"]);
   check("WEATHER_SEAL",d.weather_sealed&&d.rebated_sill,d.weather_sealed&&d.rebated_sill?"Rebated":"Review","Seal and rebate the weather sill.",["seal","rebate"]);
   check("SILL_DRAIN",d.weep_open,d.weep_open?"Open":"Closed","Keep the drainage path open.",["weep"]);
   check("WATER_BAR_HEAD",minimum(m.water_head_mm,d.required_head_mm),mm(m.water_head_mm),"Leave "+mm(d.required_head_mm)+" head above the invert.",["bar","invert","target"]);
 }
 return finish({points,surfaces,floor,clearance,worst});
}

function draw(d,v,s,r,has){
 const {title,box,text,line,circle,poly,vdim,arrow}=d,m=r.metrics;
 const floor=375,k=Math.min(465/m.developed_run_mm,305/Math.max(v.ceiling,m.total_rise_mm+v.rail,v.beam+v.tilt,v.slab));
 const X=x=>44+k*x,Y=z=>floor-k*z,mint="#dcece6",hot="#ffdbcb";
 title(15,27,"01   DEVELOPED STAIR");
 text(516,27,v.count+" R  /  "+(v.count-1)+" G","end",muted,13);
 line(530,10,530,515,"#bccdc8");
 const worst=r.worst,headCol=has("HEADROOM")?bad:m.headroom_mm<2150?"#955719":good;
 for(const t of r.surfaces){
   const a=X(t.start_mm),b=X(t.end_mm),c=Y(t.z_start_mm),e=Y(t.z_end_mm);
   const col=t.kind===worst.kind&&has("HEADROOM")?bad:ink;
   poly([[a,c],[a,c-10],[b,e-10],[b,e]],col,col===bad?hot:"#d0d8d6",1.4);
   for(let u=a+9;u<b-2;u+=9){const y=c+(e-c)*(u-a)/(b-a);line(u-6,y-1,u,y-8,muted,.65);}
 }
 const stairs=[[X(0),floor]],last=r.points.length-1;
 for(let i=0;i<last;i++){
   const [x,z]=r.points[i],next=r.points[i+1];
   stairs.push([X(x),Y(z)],[X(next[0]),Y(z)]);
 }
 const stepCol=has("RISER","GOING","STRIDE","RISE_SPREAD","GOING_SPREAD","FLIGHT_RISERS")?bad:ink;
 poly([...stairs,...r.points.toReversed().map(([x,z])=>[X(x),Y(z)+11])],"none",stepCol===bad?hot:"#e4e9e6");
 poly(stairs,stepCol,"none",1.9);
 poly(r.points.map(([x,z])=>[X(x),Y(z)]),accent,"none",1.3,dash);
 const rail=has("HANDRAIL")?bad:ink;
 for(let i=0;i<=last;i++){
   const [x,z]=r.points[i],c=X(x);
   if(i===last||i===last-1||i%3===0)line(c,Y(z),c,Y(z+v.rail),rail,1.1);
   if(i!==last)circle(c,Y(z),1.9,stepCol,stepCol);
 }
 poly(r.points.map(([x,z])=>[X(x),Y(z+v.rail)]),rail,"none",2.5);
 line(24,floor,X(m.developed_run_mm)+12,floor,ink,1);
 const pos=m.developed_run_mm*v.probe/100,base=r.floor(pos),clear=r.clearance(pos);
 line(X(pos),Y(base),X(pos),Y(base+clear),accent,1.7,"4 3");
 for(const h of [base,base+clear])circle(X(pos),Y(h),3,accent,paper);
 const wx=X(worst.u),wy=Y(worst.floor),wz=Y(worst.top);
 line(wx,wy,wx,wz,headCol,2.8);
 for(const py of [wy,wz]){circle(wx,py,3.5,headCol,paper);line(wx-7,py,wx+7,py,headCol,1.4);}
 text(17,402,worst.kind.toUpperCase()+" · MIN "+mm(worst.gap),"start",headCol,15,true);
 text(515,402,"Probe "+mm(clear),"end",accent,14,true);
 text(17,426,"At X "+fmt(worst.u),"start",muted,13);
 text(515,426,"At X "+fmt(pos),"end",muted,13);
 line(15,442,515,442,"#bccdc8");
 text(17,470,"RISE × GOING","start",muted,13);text(199,470,"2R + G","start",muted,13);text(368,470,"HANDRAIL","start",muted,13);
 text(17,496,v.rise+" × "+v.going,"start",stepCol,16,true);
 text(199,496,m.min_stride_mm+"–"+m.max_stride_mm,"start",stepCol,15,true);
 text(368,496,mm(v.rail),"start",rail,15,true);
 title(548,27,"02   GLASS GUARD");
 const barrierBad=has("LAMINATED_GUARD","BARRIER_HEIGHT","SPHERE_GAP");
 const guard=barrierBad?bad:good,scale=.085,top=163-v.height*scale;
 const gap=v.gap*.3;
 box(577,top,89-gap/2,163-top,barrierBad?hot:mint,guard);
 box(666+gap/2,top,84-gap/2,163-top,barrierBad?hot:mint,guard);
 line(575,top,752,top,guard,3);
 box(569,163,192,9,"#b4c5c2");
 vdim(566,top,163,fmt(v.height),guard);
 circle(666,116,15,"#ffffffb5",has("SPHERE_GAP")?bad:ink,1.5);
 text(666,120,"100","middle",guard,12,true);
 line(666,135,666,162,guard,1,dash);
 const glass=v.glass==="monolithic_toughened";
 box(773,57,glass?35:15,106,"#d2e7e8",guard);
 if(!glass){
   box(793,57,15,106,"#d2e7e8",guard);
   if(v.layer!=="none")box(788,57,5,106,guard,guard);
 }
 text(555,193,"Gap "+mm(v.gap),"start",guard,13,true);
 text(824,193,v.glassT+" / "+(glass?"MONO":v.layer),"end",guard,13);
 line(545,209,824,209,"#bccdc8");
 title(548,233,"03   MULLION");
 const def=has("MULLION_DEFLECTION","EXTERIOR_PROFILE")?bad:good;
 const dx=Math.min(64,m.deflection_mm*2);
 line(600,251,600,366,muted,1,dash);
 const curve=Array.from({length:41},(_,i)=>{const t=i/40;return [600+dx*(t-2*t**3+t**4)/.3125,251+115*t];});
 poly(curve,def,"none",3);
 for(const y of [252,366])circle(600,y,4,paper,ink,1.6);
 for(let i=0;i<5;i++)arrow(548,264+22*i,588,264+22*i,accent);
 text(679,263,"Peak / limit","start",muted,13);
 text(679,286,m.deflection_mm.toFixed(2)+" / "+m.allowable_mm.toFixed(2),"start",def,14,true);
 text(679,319,"Required Ix","start",muted,13);
 text(679,342,fmt(m.required_ix_mm4/10000)+" cm⁴","start",def,14,true);
 text(679,365,v.exposed?(v.laminated?"L / 240":"L / 175"):"Interior","start",muted,13);
 line(545,384,824,384,"#bccdc8");
 title(548,408,"04   WEATHER SILL");
 const seal=has("WEATHER_SEAL","SILL_DRAIN","WATER_BAR_HEAD")?bad:good;
 const inv=501-v.invert*.8;
 box(548,501,131,9,"#d3dcda");
 box(563,501-v.bar*.8,10,v.bar*.8,seal,seal);
 box(594,431,27,inv-431,"#dce7ea",ink,1.5);line(607,431,607,inv,ink);
 line(574,inv,658,inv,seal,2);
 if(v.rebate)line(652,inv,652,501,ink,2);
 if(v.weep)arrow(621,inv-7,673,inv-3,accent);
 if(v.seal)box(587,inv-8,7,8,ink,ink);
 text(699,441,"Head","start",muted,13);text(699,464,mm(m.water_head_mm),"start",seal,15,true);
 text(699,491,"Min "+mm(v.target),"start",muted,12);
 return {note:"The solid clearance line marks the governing section. Dashed blue shows the movable probe. Guard gaps and wind bow are enlarged. "+
  (v.exposed?"Wind and sill checks active.":"Interior selection. Wind and weather checks are inactive."),
  readings:[["Headroom",mm(m.headroom_mm),"HEADROOM"],["Largest gap",mm(m.largest_gap_mm),"SPHERE_GAP","BARRIER_HEIGHT","LAMINATED_GUARD"],
            ["Wind bow",v.exposed?m.deflection_mm.toFixed(2)+" mm":"Interior","MULLION_DEFLECTION","EXTERIOR_PROFILE"],
            ["Water head",v.exposed?mm(m.water_head_mm):"Interior","WEATHER_SEAL","SILL_DRAIN","WATER_BAR_HEAD"]]};
}
