const copy={
 heading:"Trace the remaining load path",
 info:"The first wall contains a new opening. The second has an existing void, shown white. Compare both wall ratios. The slab view combines positive surcharge where footprints overlap. Green identifies the governing patch when the screen passes.",
 limits:screeningNote+" Review shoring, foundations, point reactions and actual structural capacity. A 25% change is an internal referral trigger. Smaller changes may still require PE and municipal PBT submission.",
 register:"Walls, lintels and slab patches",
 pass:"The measured changes remain within the selected screens. Establish the load path and obtain all required approvals before demolition."
};
const groups=[
 ["Masonry changes",true,[
  ["remove","Second wall cut",900,[0,3500,50]],
  ["party","Alter shared party-wall nib",false],
  ["bearing","First wall carries load",false],
  ["major","Referral threshold",25,[10,25,1],"%"]
 ]],
 ["Opening and lintel",true,[
  ["material","Member","rc",[["rc","Reinforced concrete"],["steel","Steel"]]],
  ["start","Start from column face",2300,[50,4000,50]],
  ["span","Clear span",1800,[500,4000,50]],
  ["left","Left bearing",200,[50,400,10]],
  ["right","Right bearing",200,[50,400,10]],
  ["depth","Member depth",200,[80,550,10]],
  ["top","Top above finished floor",2400,[2000,3100,25]]
 ]],
 ["Suspended slab",false,[
  ["use","Loading study","residential",[["residential","Residential"],["office","Office"],["roof","Roof"]]],
  ["allowance","Declared screening limit",1.5,[.5,3,.05],"kN/m²"],
  ["suspended","Floor is suspended",true],
  ["island","Stone island dry mass",300,[80,1200,10],"kg"],
  ["kind","Second load","bathtub",[["bathtub","Bathtub"],["aquarium","Aquarium"],["jacuzzi","Jacuzzi"],
   ["timber_platform","Timber platform"],["cement_platform","Cement platform"],["skylight_kerb","Skylight kerb"]]],
  ["dry","Dry mass",55,[20,1000,5],"kg"],
  ["water","Water contents",150,[0,1800,10],"L"],
  ["users","Occupant mass",75,[0,480,5],"kg"],
  ["removed","Removed mass",15,[0,150,5],"kg"],
  ["overlap","Overlap both footprints",false]
 ]]
];
const faults={party:true,remove:2000,start:180,span:2800,depth:120,right:100,top:2160,water:580,overlap:true};
function measurements(base,v){
 const s=structuredClone(base),[a,b,c]=s.walls,f=s.slabs[0];
 s.major_pct=v.major;a.load_bearing=v.bearing;
 b.removals_mm=v.remove?[[2100,2100+v.remove]]:[];
 c.removals_mm=v.party?[[3500,3650]]:[];
 Object.assign(a.openings[0],{start_mm:v.start,span_mm:v.span,material:v.material,depth_mm:v.depth,
  bearing_left_mm:v.left,bearing_right_mm:v.right,top_mm:v.top});
 Object.assign(f,{use:v.use,suspended:v.suspended,allowance_kn_m2:v.allowance});
 f.loads[0].dry_kg=v.island;
 Object.assign(f.loads[1],{kind:v.kind,footprint_mm:v.overlap?[2100,1000,1900,1000]:[3400,2200,1900,1000],
  dry_kg:v.dry,water_l:v.water,users_kg:v.users,removed_kg:v.removed});
 return s;
}
function merge(intervals){
 const sorted=intervals.toSorted?intervals.toSorted((a,b)=>a[0]-b[0]):intervals.slice().sort((a,b)=>a[0]-b[0]);
 const merged=[];
 for(const [a,b] of sorted){
  const prev=merged.at(-1);
  if(prev&&prev[1]>=a)prev[1]=Math.max(prev[1],b);
  else merged.push([a,b]);
 }
 return merged;
}
function retained(extent,gaps){
 let x=0;
 const spans=[];
 for(const [a,b] of gaps){
  if(a>x)spans.push([x,a]);x=b;
 }
 if(x<extent)spans.push([x,extent]);
 return spans;
}
function evaluate(s){
 const a=audit(),{check,checks,metrics:m}=a,walls=[],slabs=[];
 for(const [i,raw] of s.walls.entries()){
  const id="W"+pad(i+1),first=checks.length,extent=raw.length_mm;
  const cuts=merge([...raw.removals_mm,...raw.openings.map(o=>[o.start_mm,o.start_mm+o.span_mm])]);
  const masonry=retained(extent,merge(raw.voids_mm)),removed=[];
  for(const [u,v] of masonry)for(const [l,r] of cuts)if(Math.max(u,l)<Math.min(v,r))removed.push([Math.max(u,l),Math.min(v,r)]);
  const remains=retained(extent,merge([...raw.voids_mm,...cuts]));
  const existing=sum(masonry.map(([l,r])=>r-l)),demolished=sum(removed.map(([l,r])=>r-l));
  const distances=raw.pier_faces_mm.flatMap(x=>removed.map(([l,r])=>Math.max(l-x,x-r,0)));
  const proximity=distances.length?Math.min(...distances):null;
  check("PARTY_WALL",!(raw.party&&demolished),mm(raw.party?demolished:0),"Refer party-wall changes for PE and PBT submission.",["party"],id);
  check("LOAD_PATH",!(raw.load_bearing&&demolished),mm(raw.load_bearing?demolished:0),"Hold removal of load-bearing masonry.",["bearing"],id);
  check("PIER_CLEARANCE",proximity===null||proximity>=300-1e-8,signed(proximity,"mm"),"Keep 300 mm to the structural pier.",["start","span","remove"],id);
  const members=[];
  for(const [j,o] of raw.openings.entries()){
   const pos=checks.length,tag=id+"-L"+pad(j+1),end=o.start_mm+o.span_mm;
   let left=Math.max(0,...remains.filter(([,b])=>Math.abs(b-o.start_mm)<=1e-8).map(([a])=>o.start_mm-a));
   let right=Math.max(0,...remains.filter(([a])=>Math.abs(a-end)<=1e-8).map(([,b])=>b-end));
   for(const x of raw.pier_faces_mm){
    if(x<=o.start_mm)left=Math.min(left,o.start_mm-x);
    else if(x>=end)right=Math.min(right,x-end);
    else left=right=0;
   }
   const [b,div]=lintels[o.material],need=Math.max(b,o.span_mm>2400?200:150);
   const bearing=Math.min(o.bearing_left_mm,o.bearing_right_mm),support=Math.min(left-o.bearing_left_mm,right-o.bearing_right_mm);
   const soffit=o.top_mm-o.depth_mm;
   check("LINTEL_BEARING",minimum(bearing,need),mm(bearing),"Provide at least "+need+" mm bearing at each end.",["left","right","material"],tag);
   check("BEARING_SUPPORT",minimum(support,0),mm(support),"Keep both seats on remaining masonry.",["left","right","start","span"],tag);
   check("NIB_STABILITY",minimum(Math.min(left,right),300),mm(Math.min(left,right)),"Review the short return with a PE.",["start","span"],tag);
   check("LINTEL_DEPTH",minimum(o.depth_mm,o.span_mm/div),mm(o.depth_mm),"Check preliminary depth of "+mm(o.span_mm/div)+".",["depth","material","span"],tag);
   check("CLEAR_HEADROOM",minimum(soffit,2100),mm(soffit),"Review 2,100 mm clear headroom below the soffit.",["depth","top"],tag);
   members.push({...o,id:tag,soffit_mm:soffit,retained_left_mm:left,retained_right_mm:right,required_depth_mm:o.span_mm/div,
    status:checks.slice(pos).every(c=>c.ok)?"PASS":"HOLD"});
  }
  walls.push({id,length_mm:extent,party:raw.party,existing_mm:existing,demolished_mm:demolished,removed_mm:removed,
   retained_mm:remains,lintels:members,status:checks.slice(first).every(c=>c.ok)?"PASS":"HOLD"});
 }
 const ratios=[walls,walls.filter(w=>!w.party)].map((scope,i)=>{
  const existing=sum(scope.map(w=>w.existing_mm)),removed=sum(scope.map(w=>w.demolished_mm)),ratio=existing?100*removed/existing:null;
  if(existing)check("MAJOR_REMOVAL",ratio<s.major_pct-1e-9,dec(ratio)+"%","Refer major removal for PE and municipal review.",["remove","span","major"],i?"Internal":"All masonry");
  return {existing,removed,ratio};
 });
 const submit=checks.some(c=>!c.ok&&["PARTY_WALL","LOAD_PATH","PIER_CLEARANCE","MAJOR_REMOVAL"].includes(c.code));
 check("PE_PBT_SUBMISSION",!submit,submit?"Required":"Review","Hold demolition for PE endorsement and municipal PBT submission.");
 for(const [i,slab] of s.slabs.entries()){
  const id="S"+pad(i+1),limit=Math.min(envelopes[slab.use],slab.allowance_kn_m2);
  const xs=new Set(),ys=new Set();
  const loads=slab.loads.map((p,j)=>{
   const [x,y,w,h]=p.footprint_mm;
   xs.add(x);xs.add(x+w);ys.add(y);ys.add(y+h);
   const area=w*h/1e6,delta=(p.dry_kg+p.water_l+p.users_kg-p.removed_kg)*9.80665/1000;
   return {id:id+"-Q"+pad(j+1),kind:p.kind,footprint_mm:p.footprint_mm,area_m2:area,delta_kn:delta,delta_kn_m2:delta/area};
  });
  const order=vals=>Array.from(vals).sort((a,b)=>a-b),xx=order(xs),yy=order(ys);
  let peak=0,witness=null;
  for(let i=0;i<xx.length-1;i++)for(let j=0;j<yy.length-1;j++){
   const x=xx[i],y=yy[j];
   const active=loads.filter(p=>{
    const [a,b,w,h]=p.footprint_mm;
    return a<=x&&x<a+w&&b<=y&&y<b+h&&p.delta_kn_m2>0;
   });
   const value=sum(active.map(p=>p.delta_kn_m2));
   if(value>peak){
    peak=value;
    const cells=active.map(p=>p.footprint_mm);
    const u=Math.max(...cells.map(p=>p[0])),v=Math.max(...cells.map(p=>p[1]));
    witness=[u,v,Math.min(...cells.map(p=>p[0]+p[2]))-u,Math.min(...cells.map(p=>p[1]+p[3]))-v];
   }
  }
  const ok=!slab.suspended||peak<=limit+1e-9;
  check("SLAB_SURCHARGE",ok,signed(peak,"kN/m²"),"HOLD FOR PE VERIFICATION. Check local support, shear and bending.",
   ["allowance","island","dry","users","water","overlap"],id);
  slabs.push({id,area_m2:slab.width_mm*slab.length_mm/1e6,suspended:slab.suspended,loads,allowance_kn_m2:limit,delta_kn:sum(loads.map(p=>p.delta_kn)),
   peak_kn_m2:peak,witness_mm:witness,status:ok?"PASS":"HOLD"});
 }
 Object.assign(m,{existing_mm:ratios[0].existing,demolished_mm:ratios[0].removed,removal_pct:ratios[0].ratio,
  internal_existing_mm:ratios[1].existing,internal_demolished_mm:ratios[1].removed,internal_removal_pct:ratios[1].ratio,
  lintel_count:sum(walls.map(w=>w.lintels.length)),delta_kn:sum(slabs.map(p=>p.delta_kn)),
  peak_kn_m2:Math.max(...slabs.map(p=>p.peak_kn_m2)),pe_pbt_required:submit});
 return screened(a,{walls,slabs});
}
function schedule(r){
 const rows=[csvFields],blank=n=>Array(n).fill("");
 for(const w of r.walls){
  rows.push([w.id,w.party?"party":"internal",dec(w.existing_mm),dec(w.demolished_mm),...blank(9),w.status,r.status]);
  for(const l of w.lintels)rows.push([l.id,l.material,"","",...[l.span_mm,l.bearing_left_mm,l.bearing_right_mm,l.depth_mm,l.soffit_mm].map(dec),
   ...blank(4),l.status,r.status]);
 }
 for(const s of r.slabs){
  const cap=s.suspended?dec(s.allowance_kn_m2):"";
  for(const l of s.loads)rows.push([l.id,l.kind,...blank(7),dec(l.area_m2),dec(l.delta_kn),dec(l.delta_kn_m2),cap,s.status,r.status]);
  rows.push([s.id,s.suspended?"suspended":"ground",...blank(7),dec(s.area_m2),dec(s.delta_kn),dec(s.peak_kn_m2),cap,s.status,r.status]);
 }
 return rows;
}

function draw(d,v,s,r,has){
 const {title,line,text,box}=d,m=r.metrics,col="#536499",grey="#b7c7c4",member=r.walls[0].lintels[0],slab=r.slabs[0];
 title(14,26,"01   MASONRY / mm");
 text(823,26,m.pe_pbt_required?"PE + PBT SUBMISSION REQUIRED":"CHECK BOTH REMOVAL RATIOS","end",m.pe_pbt_required?bad:muted,13,true);
 for(const [i,w] of r.walls.entries()){
  const y=60+i*42,k=550/8000;
  text(14,y+12,w.id+(w.party?" · PARTY":" · INTERNAL"),"start",muted,13);
  box(155,y,w.length_mm*k,17,paper,ink);
  for(const [a,b] of w.retained_mm)box(155+a*k,y,(b-a)*k,17,good,"none");
  for(const [a,b] of w.removed_mm)box(155+a*k,y,(b-a)*k,17,bad,"none");
  for(const x of s.walls[i].pier_faces_mm)line(155+x*k,y-5,155+x*k,y+22,ink,3);
  text(822,y+13,dec(w.demolished_mm)+" mm","end",w.status==="PASS"?ink:bad,14,true);
 }
 line(15,189,823,189,grey);
 title(14,219,"02   LINTEL / W01");title(449,219,"03   SLAB / S01");
 line(426,205,426,514,grey);
 const left=31,right=397,bottom=429,k=366/8000,sy=164/3100;
 const x=left+v.start*k,u=x+v.span*k,top=bottom-v.top*sy,soffit=top+v.depth*sy;
 const c=member.status==="HOLD"?bad:col;
 box(left,top,x-left,bottom-top,"#d8e8e1",ink);
 box(u,top,Math.max(0,right-u),bottom-top,"#d8e8e1",ink);
 box(Math.max(left,x-v.left*k),top,Math.min(right,u+v.right*k)-Math.max(left,x-v.left*k),soffit-top,c,c);
 line(15,bottom,411,bottom,ink,2);
 line(x,soffit,u,soffit,c,2);
 line(left,bottom-2100*sy,right,bottom-2100*sy,muted,1,"4 5");
 text(15,247,v.material.toUpperCase()+" · "+v.span+" mm span","start",ink,14,true);
 text(410,247,"Depth "+v.depth+" mm","end",c,14);
 text(15,460,"Seats "+v.left+" / "+v.right+" mm","start",has("LINTEL_BEARING","BEARING_SUPPORT")?bad:ink,14,true);
 text(410,460,"Soffit "+member.soffit_mm+" mm","end",has("CLEAR_HEADROOM")?bad:ink,14,true);
 text(15,493,"Shortest nib "+dec(Math.min(member.retained_left_mm,member.retained_right_mm))+" mm","start",has("NIB_STABILITY")?bad:ink,14);
 const baseX=449,baseY=251,scale=215/s.slabs[0].width_mm;
 box(baseX,baseY,215,s.slabs[0].length_mm*scale,"#f3f5f6",ink);
 for(const [i,item] of slab.loads.entries()){
  const [x,y,w,h]=item.footprint_mm;
  box(baseX+x*scale,baseY+y*scale,w*scale,h*scale,i?"#cdd4ed":"#bedbe7",col);
 }
 if(slab.witness_mm){
  const [x,y,w,h]=slab.witness_mm;
  box(baseX+x*scale,baseY+y*scale,w*scale,h*scale,"none",slab.status==="PASS"?good:bad,3);
 }
 for(const [i,item] of slab.loads.entries()){
  text(818,268+i*68,"Q0"+(i+1)+" · "+item.kind.replace("_"," "),"end",muted,12);
  text(818,291+i*68,item.delta_kn_m2.toFixed(2)+" kN/m²","end",ink,14,true);
 }
 text(449,451,v.suspended?"Limit "+dec(slab.allowance_kn_m2)+" kN/m²":"Ground supported","start",ink,14);
 text(818,451,"Peak "+m.peak_kn_m2.toFixed(2)+" kN/m²","end",has("SLAB_SURCHARGE")?bad:good,14,true);
 text(449,491,r.passed?"Verify actual support conditions":"HOLD FOR PE VERIFICATION","start",r.passed?muted:bad,14,true);
 safetyTable(r,"Wall lengths exclude existing voids. Slab rows report the peak including overlapping footprints.");
 return {note:"Red marks removal, green marks retained masonry and white marks an existing void. The dashed line marks 2,100 mm headroom. The outlined patch governs slab review.",
  readings:[["All walls",fmt(m.removal_pct)+"%","PARTY_WALL"],["Internal",fmt(m.internal_removal_pct)+"%","MAJOR_REMOVAL"],
   ["Net change",m.delta_kn.toFixed(2)+" kN"],["Local peak",m.peak_kn_m2.toFixed(2)+" kN/m²","SLAB_SURCHARGE"]]};
}
