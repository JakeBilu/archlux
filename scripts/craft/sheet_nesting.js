const copy={
 heading:"Follow the grain",
 info:"Length follows the stock grain. Visible HPL stays locked. Hidden plywood can turn through 90°. The solver prefers fewer sheets, then adjacent matching doors, then more reusable area. Dashed remnants fit at least 150 × 300 mm in either direction.",
 limits:"The sheet count describes this layout. Verify tooling, laminate data, bend direction, matching faces and actual stock before cutting. Set the OpenCutList model unit to millimetres. Resolve every finding to enable SVG and cutlist exports.",
 register:"Cutlist and reusable offcuts · millimetres",
 pass:"All blanks fit with the selected grain, trim and kerf. The SVG uses one drawing unit per millimetre."
};
const groups=[
 ["Stock and saw",true,[
  ["width","Sheet width",1220,[900,1500,10]],["length","Sheet length",2440,[1900,3200,10]],
  ["trim","Edge trim per side",10,[0,40,1]],["kerf","Saw kerf",3.2,[0,6,.1]]
 ]],
 ["Visible HPL · oak",true,[
  ["count","Door count",2,[1,8,1],"pcs"],["door","Door width",560,[380,1300,10]],
  ["height","Door length",2120,[1500,2600,10]],["lock","Keep door grain locked",true],
  ["end","End panel width",600,[450,1220,10]],["strip","Fascia width",110,[60,240,5]]
 ]],
 ["Cold-bent HPL",false,[
  ["kind","Return type","panel",[["panel","Panel · 65 mm minimum"],["plinth","Plinth · 55 mm minimum"]]],
  ["radius","Inside radius",80,[30,250,5]],["core","Substrate",18,[9,36,1]],
  ["angle","Bend angle",90,[30,180,5],"°"],["tail","Exit tangent",180,[0,750,10]]
 ]],
 ["Hidden plywood · birch",false,[
  ["backLock","Lock back panel grain",false],["back","Back panel width",1620,[800,2200,10]],
  ["shelves","Shelf count",3,[1,12,1],"pcs"],["shelf","Shelf width",1050,[400,1200,10]]
 ]]
];
const faults={door:1230,lock:false,radius:45,backLock:true};
function measurements(base,v){
 const s=structuredClone(base),[door,end,strip,curve,,shelf,back]=s.parts;
 Object.assign(s.sheet,{width_mm:v.width,length_mm:v.length,trim_mm:v.trim,kerf_mm:v.kerf});
 Object.assign(door,{width_mm:v.door,length_mm:v.height,quantity:v.count,grain_locked:v.lock});
 end.width_mm=v.end;strip.width_mm=v.strip;curve.kind=v.kind;
 Object.assign(curve.bend,{radius_mm:v.radius,substrate_mm:v.core,angle_deg:v.angle,tangent_tails_mm:[100,v.tail]});
 Object.assign(shelf,{quantity:v.shelves,width_mm:v.shelf});
 Object.assign(back,{width_mm:v.back,grain_locked:v.backLock});
 return s;
}
const um=x=>Math.round(x*1000);
const useful=([,,w,h])=>Math.min(w,h)>=150000&&Math.max(w,h)>=300000;
const area=rects=>rects.reduce((sum,[,,w,h])=>sum+w*h,0);
const asMM=([x,y,w,h])=>({x_mm:x/1000,y_mm:y/1000,width_mm:w/1000,length_mm:h/1000});
function pack(pieces,stock,kerf,longFirst,fronts){
 const sheets=[];
 const priority=([p,a,b],[q,x,y])=>{
  const front=Number(fronts.has(q.slice(0,3)))-Number(fronts.has(p.slice(0,3)));
  if(front)return front;
  const edge=Math.max(x,y)-Math.max(a,b),surface=x*y-a*b;
  return longFirst?edge||surface:surface||edge;
 };
 const order=pieces.toSorted?pieces.toSorted(priority):pieces.slice().sort(priority);
 for(const [token,w,h,locked] of order){
  const options=[[w,h,false]];
  if(!locked&&w!==h)options.push([h,w,true]);
  let best;
  for(let j=0;j<=sheets.length;j++){
   if(j===sheets.length&&best)break;
   const blanks=sheets[j]?.free??[stock];
   for(const [k,[,,a,b]] of blanks.entries()){
    for(const [width,height,rotated] of options){
     const dx=a-width,dy=b-height;
     if(dx<0||dy<0)continue;
     const short=Math.min(dx,dy),long=Math.max(dx,dy);
     if(!best||short<best.short||(short===best.short&&long<best.long)){
      best={short,long,j,k,width,height,rotated,vertical:longFirst?dx*b>=dy*a:dx>=dy};
     }
    }
   }
  }
  const {j,k,width,height,rotated,vertical}=best;
  if(j===sheets.length)sheets.push({free:[stock],pieces:[],kerfs:[]});
  const sheet=sheets[j],[[x,y,a,b]]=sheet.free.splice(k,1);
  sheet.pieces.push({id:token,rotated,rect:[x,y,width,height]});
  const dx=Math.min(kerf,a-width),dy=Math.min(kerf,b-height);
  const right=vertical?b:height,lower=vertical?width:a;
  if(dx)sheet.kerfs.push([x+width,y,dx,right]);
  if(dy)sheet.kerfs.push([x,y+height,lower,dy]);
  if(a-width>dx)sheet.free.push([x+width+dx,y,a-width-dx,right]);
  if(b-height>dy)sheet.free.push([x,y+height+dy,lower,b-height-dy]);
 }
 return sheets;
}
function compareLayouts(a,b,fronts,kerf){
 const pairs=sheets=>sheets.reduce((n,s)=>{
  const positions=new Set(s.pieces.map(({id,rect:[x,y,w]})=>[id.slice(0,3),x,y,w].join()));
  return n+s.pieces.filter(({id,rect:[x,y,w]})=>fronts.has(id.slice(0,3))&&positions.has([id.slice(0,3),x+w+kerf,y,w].join())).length;
 },0);
 const rem=sheets=>sheets.flatMap(s=>s.free.filter(useful));
 const x=rem(a),y=rem(b),big=rects=>Math.max(0,...rects.map(([,,w,h])=>w*h));
 return a.length-b.length||pairs(b)-pairs(a)||area(y)-area(x)||big(y)-big(x);
}
function evaluate(s){
 const {check,metrics:m,finish}=audit(),cutlist=[],sheets=[],offcuts=[],groups=new Map();
 const W=um(s.sheet.width_mm),H=um(s.sheet.length_mm),edge=um(s.sheet.trim_mm),kerf=um(s.sheet.kerf_mm);
 const w=W-2*edge,h=H-2*edge,stock=[edge,edge,w,h];
 const affected=[["door","height"],["end"],["strip"],["radius","tail","core","angle"],[],["shelf"],["back","backLock"]];
 let total=0,placed=0,used=0,saw=0,left=0,reuse=0;
 for(const [i,raw] of s.parts.entries()){
  const id="P"+pad(i+1),required=visibleKinds.includes(raw.kind),locked=raw.grain_locked||required;
  check("GRAIN_LOCK",!required||raw.grain_locked,raw.grain_locked?"Locked":"Free","Lock grain along the length of every visible face.",["lock"],id);
  let a=um(raw.width_mm),b=um(raw.length_mm),developed=null;
  if(raw.bend){
   const curve=raw.bend,low=raw.kind==="plinth"?55:65;
   developed=(curve.radius_mm+curve.substrate_mm)*(curve.angle_deg*(Math.PI/180))+curve.tangent_tails_mm[0]+curve.tangent_tails_mm[1];
   a=Math.ceil(developed*1000);
   check("COLD_BEND_RADIUS",minimum(curve.radius_mm,low),mm(curve.radius_mm),"Use an inside radius of at least "+low+" mm.",["radius","kind"],id);
  }
  const fits=((a<=w&&b<=h)||(!locked&&b<=w&&a<=h))&&Math.min(a,b)<=1220000;
  check("SEAM_REQUIRED",fits,(a/1000)+" × "+(b/1000),"Reduce the blank or detail an approved seam.",
    ["width","length","trim",...affected[i]],id);
  const {material,finish,thickness_mm,quantity,kind}=raw;
  const part={id,kind,material,finish,thickness_mm,quantity,width_mm:a/1000,length_mm:b/1000,developed_mm:developed,grain_locked:locked};
  cutlist.push(part);total+=quantity;
  if(fits){
   const key=[material,finish,thickness_mm].join("/");
   if(!groups.has(key))groups.set(key,{material,finish,thickness_mm,pieces:[]});
   for(let n=1;n<=quantity;n++)groups.get(key).pieces.push([id+"-"+pad(n,3),a,b,locked]);
  }
 }
 const fronts=new Set(cutlist.filter(p=>p.kind==="front"&&p.quantity>1).map(p=>p.id));
 for(const {material,finish,thickness_mm,pieces} of groups.values()){
  const orders=pieces.some(([id])=>fronts.has(id.slice(0,3)))?[new Set(),fronts]:[new Set()];
  const layouts=[true,false].flatMap(mode=>orders.map(first=>pack(pieces,stock,kerf,mode,first)))
   .sort((a,b)=>compareLayouts(a,b,fronts,kerf))[0];
  for(const layout of layouts){
   const sheet=sheets.length+1,placements=layout.pieces.map(({id,rotated,rect})=>({id,rotated,...asMM(rect)}));
   const partArea=area(layout.pieces.map(p=>p.rect)),cutArea=area(layout.kerfs),freeArea=area(layout.free);
   used+=partArea;saw+=cutArea;left+=freeArea;placed+=placements.length;reuse+=area(layout.free.filter(useful));
   offcuts.push(...layout.free.map(r=>({sheet,reusable:useful(r),...asMM(r)})));
   check("AREA_BALANCE",partArea+cutArea+freeArea===w*h,(w*h/1e12).toFixed(3)+" m²","Balance parts, kerf and remnants.",[],"S"+pad(sheet));
   sheets.push({sheet,material,finish,thickness_mm,placements,kerfs:layout.kerfs.map(asMM),utilization_pct:100*partArea/(W*H)});
  }
 }
 const gross=sheets.length*W*H,pct=gross?100*used/gross:0;
 Object.assign(m,{sheet_count:sheets.length,piece_count:total,placed_count:placed,unplaced_count:total-placed,
  utilization_pct:pct,waste_pct:gross?100-pct:0,stock_m2:gross/1e12,parts_m2:used/1e12,kerf_m2:saw/1e12,
  offcut_m2:left/1e12,trim_m2:(gross-sheets.length*w*h)/1e12,reusable_m2:reuse/1e12,reusable_count:offcuts.filter(r=>r.reusable).length});
 return finish({sheet:s.sheet,cutlist,sheets,offcuts});
}
function schedule(r){
 return [csvFields,...r.cutlist.map(p=>[p.id+"-"+p.kind,p.length_mm,p.width_mm,p.thickness_mm,p.quantity,
  p.material+"-"+p.finish,p.grain_locked?"grain-locked":"rotatable"])];
}

// Physical copies use the actual stock size. The on-screen overview below
// scales all sheets to fit the board, independently of this export.
function layoutSVG(r,space){
 if(!r.passed)throw new Error("Resolve findings before issuing stock layouts.");
 const {width_mm:w,length_mm:h}=r.sheet,rows=Math.max(1,Math.round(Math.sqrt(r.sheets.length/3)));
 const cols=Math.ceil(r.sheets.length/rows);
 const f=n=>Math.sign(n)*Math.floor(Math.abs(n)*10000+.5)/10000;
 const W=f(cols*(w+120)+120),H=f(Math.ceil(r.sheets.length/cols)*(h+240)+120);
 const parts=[`<svg xmlns="${space}" width="${W}mm" height="${H}mm" viewBox="0 0 ${W} ${H}" role="img" font-family="monospace" fill="#163432">`,
  "<title>G50 · Millimetre cutting layout · Grain runs down each sheet</title>",
  "<desc>Solid parts, dark saw paths and dashed reusable offcuts. R indicates rotation.</desc>",
  `<rect width="${W}" height="${H}" fill="white"/>`];
 const rect=(p,style)=>`<rect x="${p.x_mm}" y="${p.y_mm}" width="${p.width_mm}" height="${p.length_mm}" ${style}/>`;
 for(const [i,s] of r.sheets.entries()){
  const x=f(120+i%cols*(w+120)),y=f(240+Math.floor(i/cols)*(h+240)),key="S"+pad(s.sheet);
  const title=`${key} · ${s.material} / ${s.finish} · ${s.thickness_mm} mm`,font=f(Math.min(55,w/(.65*title.length)));
  parts.push(`<g id="${key}" transform="translate(${x} ${y})">`,
   `<text x="0" y="-85" font-size="${font}">${title}</text>`,
   `<text x="0" y="-22" font-size="${font}">${w} × ${h} mm · grain ↓</text>`,
   `<rect width="${w}" height="${h}" fill="#f0f2f1" stroke="#163432" stroke-width="2"/>`,
   `<path d="M-48 0 V${h} l-18 -32 m18 32 18 -32" stroke="#126456" stroke-width="6" fill="none"/>`);
  for(const p of s.kerfs)parts.push(rect(p,'class="kerf" fill="#526763"'));
  for(const p of s.placements){
   const a=p.width_mm,b=p.length_mm,label=p.id+(p.rotated?" R":"");
   const size=Math.min(64,Math.max(a,b)/13,Math.min(a,b)/3.4),fill=s.material==="hpl"?"#dbece7":"#f1e4ce";
   parts.push(rect(p,`class="part" id="${p.id}" fill="${fill}" stroke="#163432" stroke-width="1"`),
    `<g transform="translate(${f(p.x_mm+a/2)} ${f(p.y_mm+b/2)}) rotate(${a<b?-90:0})" text-anchor="middle" font-size="${f(size)}">`,
    `<text y="${f(-.32*size)}">${label}</text>`,`<text y="${f(1.1*size)}">${a} × ${b}</text></g>`);
  }
  for(const p of r.offcuts.filter(o=>o.sheet===s.sheet&&o.reusable)){
   const a=p.width_mm,b=p.length_mm,size=Math.min(42,a/13,b/3);
   parts.push(rect(p,'class="offcut" fill="#fff" stroke="#126456" stroke-width="2" stroke-dasharray="12 8"'),
    `<text x="${f(p.x_mm+a/2)}" y="${f(p.y_mm+b/2)}" text-anchor="middle" font-size="${f(size)}" fill="#126456">${a} × ${b}</text>`);
  }
  parts.push("</g>");
 }
 return [...parts,"</svg>"].join("\n")+"\n";
}
function draw(d,v,s,r,has){
 const {box,text,line,arrow,title}=d,m=r.metrics;
 const n=r.sheets.length,w=s.sheet.width_mm,h=s.sheet.length_mm;
 const cols=Math.min(6,n),rows=Math.ceil(n/cols),slot=800/cols,step=345/rows;
 const k=Math.min((step-38)/h,(slot-25)/w);
 title(14,24,"01   SHEET LAYOUT");
 text(824,24,`${w} × ${h} mm   /   trim ${v.trim}   /   kerf ${v.kerf}`,"end",muted,14);
 for(const [i,sheet] of r.sheets.entries()){
  const x=20+i%cols*slot+(slot-k*w)/2,y=69+Math.floor(i/cols)*step;
  const color=sheet.material==="hpl"?good:accent,fill=sheet.material==="hpl"?"#dbece7":"#f1e4ce";
  text(x+w*k/2,y-10,`S${pad(i+1)} · ${sheet.material==="hpl"?"HPL":"PLY"}`,"middle",color,13,true);
  box(x,y,k*w,k*h,"#e8edeb",muted,1);
  arrow(x-8,y+1,x-8,y+k*h,color);
  for(const p of sheet.placements){
   const px=x+p.x_mm*k,py=y+p.y_mm*k,a=p.width_mm*k,b=p.length_mm*k;
   const cx=px+a/2,cy=py+b/2,rotated=b>a;
   box(px,py,a,b,fill,color,1);
   const label=p.id.slice(0,3)+(p.rotated?" R":"");
   const size=Math.min(14,Math.max(a,b)/(label.length*.7+1),Math.min(a,b)*.75);
   if(size>=7){
    const t=text(cx,cy+size*.35,label,"middle",ink,size,true);
    if(rotated)t.setAttribute("transform",`rotate(-90 ${cx} ${cy})`);
   }
  }
  for(const o of r.offcuts.filter(o=>o.sheet===i+1&&o.reusable)){
   box(x+o.x_mm*k,y+o.y_mm*k,o.width_mm*k,o.length_mm*k,paper,muted,.9,{"stroke-dasharray":"3 3"});
  }
 }
 line(14,392,824,392,"#becdc7");title(14,418,"02   STOCK BALANCE");
 const curve=r.cutlist[3];
 text(824,418,`Curve P04   /   ${curve.width_mm} mm developed`,"end",has("COLD_BEND_RADIUS")?bad:ink,14,true);
 let end=14;
 const entries=[["Parts",m.parts_m2,good],["Reusable",m.reusable_m2,"#28628a"],
   ["Other offcuts",m.offcut_m2-m.reusable_m2,accent],["Saw + trim",m.kerf_m2+m.trim_m2,muted]];
 for(const [i,[caption,value,color]] of entries.entries()){
  const span=810*value/m.stock_m2;
  box(end,434,span,16,color,"none");end+=span;
  const x=15+204*i;
  box(x,468,9,9,color,"none");
  text(x+16,477,caption,"start",muted,13);
  text(x,503,value.toFixed(3)+" m²","start",ink,16,true);
 }
 const offcutRows=r.offcuts.filter(o=>o.reusable).map((o,i)=>{
  const stock=r.sheets[o.sheet-1];
  return ["S"+pad(o.sheet)+" / remnant "+(i+1),o.length_mm,o.width_mm,stock.thickness_mm,1,
    stock.material+"-"+stock.finish,"reusable"];
 });
 tableView([...schedule(r),...offcutRows],"CSV contains the required pieces only. Reusable offcuts follow the parts in this view.");
 return {note:(r.passed?"":"Partial layout only. Resolve findings to release the cutlist and SVG. ")+
  "Arrows follow the grain. R marks a quarter turn. Dashed rectangles are reusable offcuts.",
  readings:[["Sheets",n],["Placed",m.placed_count+" / "+m.piece_count,"SEAM_REQUIRED"],["Used",fmt(m.utilization_pct)+"%"],["Reusable",m.reusable_count+" pcs"]]};
}
