const copy={
 heading:"Read the takeoff",
 info:"Each H label is a horizontal operation. Match each W elevation to the same stroke colour and pattern in plan. Dimensions are in millimetres. The operation totals count stacked finishes separately.",
 limits:"This synthetic sheet accepts measurements and fixed trade terms only. Keep tiling workmanship separate from the purchase of finish tiles. Recheck wall heights and finished-floor sill levels on site.",
 pass:"Every wall has a measured elevation and every quantity sits outside the plan. The sheet is ready for review."
};
const groups=[
 ["Plan dimensions",true,[
   ["width","Overall width",9600,[9200,12500,50]],["depth","Overall length",6900,[6100,8900,50]],
   ["division","Left bay width",5200,[3800,5500,50]],["line","Rear bay length",3600,[2450,4600,50]]
 ]],
 ["Wall elevations",true,[
   ["masonry","Masonry height",2950,[2000,4000,10]],["demolish","Demolition height",2850,[1800,3900,10]],
   ["masonrySet","Masonry height surveyed",true],["opening","Window brick-up length",2100,[850,3100,10]],
   ["infill","Infill height",1200,[350,2300,10]],["sill","Window sill above floor",900,[0,1500,10]],
   ["datum","Sill datum surveyed",true]
 ]],
 ["Kitchen counter scope",false,[
   ["material","Construction","cast_counter",[["cast_counter","Cast-in-situ concrete"],["brick_counter","Brick"]]],
   ["counter","Counter length",2400,[1200,3100,50]],["projection","Counter depth",650,[450,950,10]],
   ["work","Tiling workmanship",true],
   ["supply","Finish tile supply","out",[["out","Excluded"],["in","Included"],["hold","Unconfirmed"]]]
 ]]
];
const faults={masonrySet:false,datum:false,supply:"hold"};
function measurements(base,v){
 const s=structuredClone(base),a=s.areas,w=s.walls;
 s.width_mm=v.width;s.length_mm=v.depth;
 for(let i=0;i<4;i++){
   const x=i>1?v.division:0,y=i%2?v.line:0;
   Object.assign(a[i],{x_mm:x,y_mm:y,width_mm:x?v.width-x:v.division,length_mm:y?v.depth-y:v.line});
 }
 Object.assign(a[4],{kind:v.material,x_mm:v.width-v.counter-300,width_mm:v.counter,length_mm:v.projection,tiling_workmanship:v.work,tile_supply:v.supply==="in"});
 if(v.supply==="hold")delete a[4].tile_supply;
 Object.assign(w[0],{y_mm:v.line,length_mm:v.division,height_mm:v.masonry});
 if(!v.masonrySet)delete w[0].height_mm;
 Object.assign(w[1],{x_mm:v.division,length_mm:v.line,height_mm:v.demolish});
 Object.assign(w[2],{x_mm:v.division+500,length_mm:v.opening,height_mm:v.infill,sill_mm:v.sill});
 if(!v.datum)delete w[2].sill_mm;
 return s;
}

const roundUnit=n=>Math.floor(n+.5+1e-9);
const amount=(w,h)=>{
 const display=n=>(roundUnit(n*100)/100).toFixed(2);
 return display(w*h/1e6)+" m² / "+display(w*h/92903.04)+" sqft";
};
const trade={floor:"FLOOR",screed:"SCREED",tiling:"TILING",apron:"APRON",cast_counter:"CAST COUNTER",brick_counter:"BRICK COUNTER",
 masonry:"MASONRY",demolition:"DEMOLITION",window_infill:"WINDOW INFILL"};
const itemId=(kind,i)=>kind+String(i+1).padStart(2,"0");
function sheetFor(s,namespace=""){
 const ascii="#172D29",sub="#405C57",signal="#AE391B";
 const lines=['<svg xmlns="'+namespace+'" width="420mm" height="297mm" viewBox="0 0 1584 1120" role="img" aria-label="Wet works plan and elevations" font-family="monospace" stroke-width="0.5pt" style="font-variant-numeric:tabular-nums">',
   '<metadata>'+JSON.stringify(s)+'</metadata>'];
 const labels=[],leaders=[];
 const rect=(x,y,w,h,fill="none",stroke=ascii)=>lines.push('<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" fill="'+fill+'" stroke="'+stroke+'"/>');
 function line(a,b,c,d,color=ascii,weight=1,dash="none",role="ink"){
   lines.push('<line x1="'+a+'" y1="'+b+'" x2="'+c+'" y2="'+d+'" stroke="'+color+'" stroke-width="'+weight+'" stroke-dasharray="'+dash+'" data-line="'+role+'"/>');
   if(role.startsWith("H"))leaders.push([Math.min(a,c)-.5,Math.min(b,d)-.5,Math.max(a,c)+.5,Math.max(b,d)+.5,role]);
 }
 function label(x,y,text,size=17,color=ascii,anchor="start",role="note"){
   const advance=roundUnit(text.length*size*.61);
   lines.push('<text x="'+x+'" y="'+y+'" font-size="'+size+'" fill="'+color+'" text-anchor="'+anchor+'" dominant-baseline="central" textLength="'+advance+'" lengthAdjust="spacingAndGlyphs" data-label="'+role+'">'+text+'</text>');
   const w=Math.max(advance,text.length*size*.61),x0=x-w*({middle:.5,start:0,end:1}[anchor]);
   labels.push([x0-1,y-.67*size,x0+w+1,y+.67*size,role]);
 }
 rect(0,0,1584,1120,"#FFFFFF","none");
 label(36,42,"ARCHLUX  /  WET WORKS",28);
 label(1548,42,"G39  /  A3  /  MM",18,signal,"end");
 line(36,76,1548,76);
 label(792,97,"PLAN  /  W × L",16,sub,"middle");
 const w=s.width_mm,h=s.length_mm,k=Math.min(824/w,518/h),x0=roundUnit((1584-w*k)/2),y0=roundUnit(390-h*k/2);
 rect(x0,y0,roundUnit(w*k),roundUnit(h*k),"#F8FAF9");
 const positions=[];
 for(const [i,row] of s.areas.entries()){
   const x=x0+roundUnit(row.x_mm*k),y=y0+roundUnit(row.y_mm*k),a=roundUnit(row.width_mm*k),b=roundUnit(row.length_mm*k);
   positions.push({x,y,a,b,i});
   rect(x,y,a,b,row.kind.endsWith("counter")?"#C9D5D4":["#E7EFEF","#EFEAE2","#E2ECE4","#F5F3EE"][i%4]);
   if(row.kind==="tiling"){
     for(let u=x+26;u<x+a;u+=26)line(u,y,u,y+b,"#B4CAC3");
     for(let v=y+26;v<y+b;v+=26)line(x,v,x+a,v,"#B4CAC3");
   }
 }
 // Departure ports are distinct before we sort by margin and route elbows.
 const ports=[];
 for(const p of positions.sort((a,b)=>a.b-b.b||a.i-b.i)){
   const levels=Array.from({length:p.b-1},(_,i)=>p.y+1+i);
   const distance=y=>Math.abs(2*y-2*p.y-p.b);
   const src=levels.sort((a,b)=>distance(a)-distance(b)||a-b).find(a=>ports.every(r=>Math.abs(a-r.src)>=4));
   ports.push({...p,src,side:2*p.x+p.a-1584});
 }
 ports.sort((a,b)=>a.side-b.side||a.i-b.i);
 const count=Math.min(6,Math.max(ports.length-6,ports.filter(p=>p.side<=0).length));
 for(const side of [-1,1]){
   const group=(side===-1?ports.slice(0,count):ports.slice(count)).sort((a,b)=>a.src-b.src),n=group.length;
   for(const [j,p] of group.entries()){
     const y=roundUnit(110+(j+.5)*556/n),rank=y<p.src?j:n-j-1;
     const elbow=792+side*(439+9*rank),end=792+side*493,start=p.x+(side<0?0:p.a);
     const row=s.areas[p.i],code=itemId("H",p.i),x=side<0?24:1292;
     line(start,p.src,elbow,p.src,sub,1,"none",code);
     if(p.src!==y)line(elbow,p.src,elbow,y,sub,1,"none",code);
     line(elbow,y,end,y,sub,1,"none",code);
     rect(start-3,p.src-3,6,6,signal,signal);
     label(x,y-30,code+"  "+trade[row.kind],17,signal,"start",code);
     label(x,y-6,row.width_mm+" × "+row.length_mm+" mm",16,ascii,"start",code);
     label(x,y+17,amount(row.width_mm,row.length_mm),16,sub,"start",code);
     if(row.kind.endsWith("counter")){
       const included=x=>x===undefined?"?":x?"IN":"OUT";
       label(x,y+39,"Tiling work "+included(row.tiling_workmanship)+" / Tile supply "+included(row.tile_supply),13,
             row.tile_supply===undefined?signal:ascii,"start",code);
     }
   }
 }
 line(36,701,1548,701);
 label(36,728,"ELEVATIONS  /  L × H  /  SILL FROM FINISHED FLOOR",17,sub);
 for(const [i,row] of s.walls.entries()){
   const x=x0+roundUnit(row.x_mm*k),y=y0+roundUnit(row.y_mm*k),run=row.length_mm,high=row.height_mm,sill=row.sill_mm??0;
   const color=["#23655D","#9E452C","#3F518C"][i],dash=["none","11 5","3 4"][i];
   const dx=row.axis==="x"?roundUnit(run*k):0,dy=dx?0:roundUnit(run*k),code=itemId("W",i);
   line(x,y,x+dx,y+dy,color,7,dash,code);
   const space=1512/s.walls.length,cx=36+roundUnit((i+.5)*space);
   lines.push('<g data-elevation="'+code+'">');
   label(cx,766,code+"  "+trade[row.kind],17,color,"middle");
   if(!high||row.kind==="window_infill"&&row.sill_mm===undefined){
     rect(cx-132,802,264,125,"#FFF0E9",signal);
     label(cx,865,high?"SILL REQUIRED":"HEIGHT REQUIRED",18,signal,"middle");
   }else{
     const scale=Math.min((space-60)/run,143/(high+sill));
     const a=roundUnit(scale*run),b=roundUnit(scale*high),step=roundUnit(scale*sill),u=cx-Math.floor(a/2);
     rect(u,938-b-step,a,b,"#F2F4F3",color);line(u,938-b-step,u+a,938-b-step,color,5,dash);
     line(u-9,938,u+a+9,938,sub);
     if(row.kind==="window_infill"){
       for(const pos of [u,u+a])line(pos,938-step,pos,938,color,1,"4 3");
       label(cx,1019,"Sill "+sill+" mm",15,sub,"middle");
     }
     label(cx,968,run+" × "+high+" mm",17,ascii,"middle");
     label(cx,993,amount(run,high),16,sub,"middle");
   }
   lines.push("</g>");
 }
 line(36,1046,1548,1046);
 label(36,1080,"H  /  PLAN OPERATION     W  /  WALL AND PAIRED ELEVATION",16,sub);
 label(1548,1080,"IN = INCLUDED    OUT = EXCLUDED    /    NTS",16,sub,"end");
 lines.push("</svg>");
 const overlap=(a,b)=>a[0]<=b[2]&&b[0]<=a[2]&&a[1]<=b[3]&&b[1]<=a[3];
 let collisions=0,crossings=0;
 for(const [i,a] of labels.entries())for(const b of [...labels.slice(i+1),...leaders])if(overlap(a,b))collisions++;
 for(const [i,a] of leaders.entries())for(const b of leaders.slice(i+1))if(a[4]!==b[4]&&overlap(a,b))crossings++;
 return {markup:lines.join("\n"),collisions,crossings,count:labels.length,
   outside:labels.filter(a=>a[0]<0||a[1]<0||a[2]>1584||a[3]>1120).length,
   margin:labels.every(a=>!a[4].startsWith("H")||a[2]<360||a[0]>1224)};
}

function evaluate(s){
 const {check,metrics:m,checks,finish}=audit();
 m.area_count=s.areas.length;m.wall_count=s.walls.length;m.horizontal_m2=0;m.vertical_m2=0;m.elevation_count=0;
 for(const [i,row] of s.areas.entries()){
   m.horizontal_m2+=row.width_mm*row.length_mm/1e6;
   const inside=row.x_mm+row.width_mm<=s.width_mm&&row.y_mm+row.length_mm<=s.length_mm;
   check("AREA_BOUNDS",inside,amount(row.width_mm,row.length_mm),"Keep the rectangle in plan.",["width","depth"],itemId("H",i));
   if(row.kind.endsWith("counter")){
     check("COUNTER_SCOPE",typeof row.tile_supply==="boolean"&&typeof row.tiling_workmanship==="boolean",
       row.tile_supply===undefined?"Unconfirmed":"Separate items","Confirm workmanship and finish tile supply separately.",["supply"],itemId("H",i));
   }
 }
 for(const [i,r] of s.walls.entries()){
   const code=itemId("W",i);
   const inside=r.x_mm+(r.axis==="x"?r.length_mm:0)<=s.width_mm&&r.y_mm+(r.axis==="y"?r.length_mm:0)<=s.length_mm;
   m.vertical_m2+=r.length_mm*(r.height_mm??0)/1e6;
   check("WALL_BOUNDS",inside,mm(r.length_mm),"Keep the full run inside the plan.",["division","opening"],code);
   check("WALL_HEIGHT",r.height_mm>0,r.height_mm?mm(r.height_mm):"Missing","Measure every wall height before issue.",["masonrySet"],code);
   if(r.kind==="window_infill")check("SILL_DATUM",r.sill_mm!==undefined,r.sill_mm===undefined?"Missing":mm(r.sill_mm),
     "Measure the window sill from finished floor.",["datum"],code);
 }
 const sheet=sheetFor(s);
 if(checks.every(c=>c.ok)){
   Object.assign(m,{elevation_count:s.walls.length,label_count:sheet.count,collision_count:sheet.collisions,outside_count:sheet.outside,
      leader_crossings:sheet.crossings,leader_count:s.areas.length});
   check("PAIRED_ELEVATION",true,m.elevation_count,"Pair every vertical item with a measured elevation.");
   check("EXTERIOR_LABELS",sheet.margin,m.leader_count,"Keep quantities in the exterior margin.");
   check("LABEL_COLLISION",!sheet.collisions&&!sheet.outside,sheet.collisions+sheet.outside,"Separate labels and leaders.");
   check("LEADER_CROSSING",!sheet.crossings,sheet.crossings,"Keep each leader path clear.");
   const safe=s.areas.concat(s.walls).every(row=>Object.hasOwn(trade,row.kind));
   check("APPROVED_CONTENT",safe,safe?"Controlled labels":"Review","Use only the fixed trade vocabulary.");
 }
 return finish({sheet});
}
function exportSheet(spec){return sheetFor(spec,svg.namespaceURI).markup+"\n";}
function draw(d,v,s,r,has){
 const m=r.metrics;
 $("masonry").disabled=!v.masonrySet;$("sill").disabled=!v.datum;
 $("saveDrawing").disabled=!r.passed;
 $("saveDrawing").textContent=r.passed?"Save A3 SVG":"SVG on hold";
 d.sheet(exportSheet(s));
 return {note:r.passed?"All H quantities sit in the margins. Colour and stroke pattern pair each wall with its elevation. Enlarge for dimensions.":
   "Draft only. Confirm missing heights, levels and counter scope before issuing a drawing.",
   readings:[["Horizontal work",m.horizontal_m2.toFixed(2)+" m²","AREA_BOUNDS"],["Wall work",v.masonrySet?m.vertical_m2.toFixed(2)+" m²":"Pending","WALL_HEIGHT"],
             ["Elevations",m.elevation_count+" / "+m.wall_count,"SILL_DATUM","WALL_HEIGHT"],["Collisions",m.collision_count??"On hold","LABEL_COLLISION","LEADER_CROSSING"]]};
}
