const copy={
 heading:"Ponding record",
 info:"The dry perimeter is the zero datum. Volume integrates the sloping floor with both traps plugged. Export a blank checklist to record actual water levels, times and observations.",
 limits:"These are project screening limits. Confirm membrane cure, test loads, threshold details and the complete seat anchorage with the responsible specialists before site work.",
 pass:"The model drains to its traps and the selected courses clear the minimum edge cut. The site test still needs measured readings."
};
const groups=[
 ["Screed and drains",true,[
   ["dryFall","Dry-zone fall",12.5,[0,32,.5]],["wetFall","Shower fall",14,[0,36,.5]],
   ["trap","Dry trap across room",50,[15,85,1],"%"],
   ["drain","Shower drain","linear",[["linear","Full-width channel"],["point","Point trap"]]],
   ["drop","Shower recess",20,[0,35,1]],["flat","Include a level patch",false]
 ]],
 ["Tile layout",true,[
   ["module","Module","600x600",[["300x600","300 × 600"],["600x600","600 × 600"],["600x1200","600 × 1200"]]],
   ["layout","Set out from","center",[["center","Centre · equal cuts"],["edge","Edge · full first tile"]]],
   ["grout","Grout joint",2,[1,3,.1]],["waste","Waste allowance",10,[8,15,1],"%"]
 ]],
 ["Room envelope",false,[
   ["width","Width",2000,[1600,3200,10]],["length","Length",3200,[2600,4200,10]],
   ["height","Full wall height",2900,[2400,3400,10]],["shower","Shower length",1200,[900,1700,10]]
 ]],
 ["Water test and upturns",false,[
   ["step","Door water stop",25,[10,40,1]],["hours","Test duration",24,[12,60,1],"h"],
   ["water","Waterline above datum",12,[1,35,1]],["general","General upturn",350,[100,600,10]],
   ["splash","Splash upturn",1900,[600,2300,10]],["niche","Wrap full niche",true],
   ["door","Seal full threshold",true]
 ]],
 ["Fold-down seat",false,[
   ["heightSeat","Mounting height",455,[380,560,5]],["folded","Folded projection",80,[50,140,5]],
   ["deployed","Seat projection",440,[360,650,5]],["screen","Wall to screen",1120,[700,1600,10]],
   ["substrate","Substrate","masonry",[["masonry","Solid masonry"],["hollow","Hollow block"],["lightweight","Lightweight partition"]]],
   ["backing","Structural backing plate",false],["rating","Assembly rating",160,[70,230,5],"kg"]
 ]]
];
const faults={width:1840,layout:"edge",flat:true,drop:10,step:15,splash:1400,substrate:"hollow",rating:120};
function measurements(base,v){
 const s=structuredClone(base),dry=v.length-v.shower;
 s.room={width_mm:v.width,length_mm:v.length,height_mm:v.height,shower_length_mm:v.shower};
 s.dry={drain:"point",x_mm:v.width*v.trap/100,y_mm:dry/2,fall_mm:v.dryFall};
 if(v.flat)s.dry.stations=[{at:.5,rise_mm:v.dryFall/2},{at:.75,rise_mm:v.dryFall/2}];
 s.shower={drain:v.drain,drop_mm:v.drop,fall_mm:v.wetFall,...(v.drain==="linear"?
   {channel_width_mm:v.width}:{x_mm:v.width/2,y_mm:v.shower/2})};
 s.threshold_mm=v.step; s.ponding={hours:v.hours,level_mm:v.water};
 Object.assign(s.membrane,{general_mm:v.general,splash_mm:v.splash,niche_covered_mm:v.niche?600:450,threshold_covered_mm:v.door?850:720});
 s.seat={height_mm:v.heightSeat,folded_mm:v.folded,projection_mm:v.deployed,screen_distance_mm:v.screen,
   substrate:v.substrate,backing_plate:v.backing,rated_kg:v.rating};
 const [w,h]=v.module.split("x").map(Number);
 Object.assign(s.tile,{width_mm:w,height_mm:h,grout_mm:v.grout,layout:v.layout,waste_pct:v.waste,pieces_per_box:1440000/(w*h)});
 return s;
}
function gridRow(span,tile,joint,layout) {
 const count=Math.ceil((span+joint)/(tile+joint)),tail=span-(count-1)*(tile+joint);
 const best=count===1?span:(tail+tile)/2;
 const first=layout==="center"||count===1?best:tile, last=layout==="center"||count===1?best:Math.max(0,tail);
 return {count,first,last,best,min:Math.min(first,last),joints:Array.from({length:count-1},(_,i)=>first+joint/2+i*(tile+joint))};
}
function evaluate(s){
 const {check,metrics:m,warnings,finish}=audit(),room=s.room,t=s.tile,mem=s.membrane,b=s.seat;
 const w=room.width_mm,l=room.length_mm,h=room.height_mm,depth=room.shower_length_mm,dry=l-depth;
 const step=s.threshold_mm,drop=s.shower.drop_mm,water=s.ponding.level_mm;
 check("SHOWER_DROP",between(drop,15,25)||(!drop&&s.shower.drain==="linear"),mm(drop),"Recess 15–25 mm or use a flush linear drain.",["drop","drain"]);
 check("WATER_STOP",step>=20,mm(step),"Provide at least a 20 mm door water stop.",["step"]);
 if(step>=20&&step<25)warnings.push("Confirm the doorway detail below the 25 mm preferred step.");
 function zone(name,z,depth,drop){
   const linear=z.drain==="linear", x=z.x_mm,y=z.y_mm,fall=z.fall_mm;
   const profile=[[0,0],...(z.stations??[]).map(p=>[p.at,p.rise_mm]),[1,fall]];
   const sides=linear?[["channel",depth,depth]]:[
    ["front",y,Math.hypot(Math.max(x,w-x),y)],["right",w-x,Math.hypot(w-x,Math.max(y,depth-y))],
    ["rear",depth-y,Math.hypot(Math.max(x,w-x),depth-y)],["left",x,Math.hypot(x,Math.max(y,depth-y))]];
   const runs=[];
   check("GRATE_LEVEL",true,"Flush","Keep the grate below or flush with the screed.",[],name);
   if(linear)check("CHANNEL_WIDTH",z.channel_width_mm===w,mm(z.channel_width_mm),"Span the full shower width.",[],name);
   for(const [side,run,diagonal] of sides)for(let i=1;i<profile.length;i++){
     const [f,a]=profile[i-1],[g,b]=profile[i];
     const slope=(b-a)/((g-f)*run), valley=(b-a)/((g-f)*diagonal), target=name+"."+side+"."+i;
     const ids=name==="dry"?["dryFall","trap","flat"]:["wetFall","drain"];
     check("BACKFALL",minimum(slope,0),ratio(slope),"Direct every segment towards the trap.",ids,target);
     check("PONDING",minimum(Math.min(slope,valley),1/120),ratio(Math.min(slope,valley)),"Keep every drainage path at 1:120 or steeper.",ids,target);
     check("SLIP_SLOPE",slope<=1/45+1e-9,ratio(slope),"Keep the face slope at 1:45 or shallower.",ids,target);
     runs.push({slope,valley});
   }
   if(runs.some(r=>!between(r.slope,1/100,1/80)))warnings.push(name+" has faces outside the preferred 1:80 to 1:100 range.");
   // Integrate rise over the plan. The area of a nested point-drain
   // contour grows as the square of its fractional radius.
   let mean=0;
   for(let i=1;i<profile.length;i++){
     const [f,a]=profile[i-1],[g,b]=profile[i];
     mean+=linear?(g-f)*(a+b)/2:a*(g*g-f*f)+(b-a)/(g-f)*(2*(g**3-f**3)/3-f*(g*g-f*f));
   }
   return {profile,runs,water:w*depth*(water+drop+fall-mean)/1e6,limited:runs.some(r=>r.valley<1/120-1e-9||r.slope>1/45+1e-9)};
 }
 const dryZone=zone("dry",s.dry,dry,0), showerZone=zone("shower",s.shower,depth,drop);
 check("TEST_DURATION",between(s.ponding.hours,24,48),s.ponding.hours+" h","Plan a 24–48 h test.",["hours"]);
 check("FLOOD_COVER",water>0,mm(water),"Cover all high points.",["water"]);
 check("OVERTOP",water<step,mm(water),"Keep the water below the door stop.",["water","step"]);
 m.ponding_l=dryZone.water+showerZone.water; m.static_head_mm=water+Math.max(s.dry.fall_mm,drop+s.shower.fall_mm);
 m.freeboard_mm=step-water; m.test_hours=s.ponding.hours;m.shower_drop_mm=drop;
 check("MEMBRANE_GENERAL",between(mem.general_mm,300,h),mm(mem.general_mm),"Turn general membrane up at least 300 mm.",["general"]);
 check("MEMBRANE_SPLASH",between(mem.splash_mm,1800,h),mm(mem.splash_mm),"Protect splash walls to at least 1,800 mm.",["splash"]);
 check("MEMBRANE_THRESHOLD",mem.threshold_covered_mm>=mem.threshold_width_mm,mm(mem.threshold_covered_mm),"Waterproof the full threshold.",["door"]);
 check("MEMBRANE_NICHE",mem.niche_covered_mm>=mem.niche_width_mm,mm(mem.niche_covered_mm),"Wrap the entire niche.",["niche"]);
 m.legroom_mm=Math.min(depth,b.screen_distance_mm)-b.projection_mm;
 check("SEAT_HEIGHT",between(b.height_mm,430,480),mm(b.height_mm),"Set seat height between 430 and 480 mm.",["heightSeat"]);
 check("SEAT_FOLDED",b.folded_mm<=95,mm(b.folded_mm),"Keep folded projection within 95 mm.",["folded"]);
 check("SEAT_LEGROOM",minimum(m.legroom_mm,550),mm(m.legroom_mm),"Leave 550 mm clear past the seat.",["deployed","screen","shower"]);
 check("SEAT_BACKING",b.substrate==="masonry"||b.backing_plate,b.substrate,"Use solid masonry or a structural backing plate.",["substrate","backing"]);
 check("SEAT_RATING",b.rated_kg>=150,b.rated_kg+" kg","Verify a complete anchor rating of at least 150 kg.",["rating"]);
 check("GROUT",between(t.grout_mm,1.5,2),mm(t.grout_mm),"Allow 1.5–2.0 mm joints.",["grout"]);
 check("WASTE",between(t.waste_pct,10,12),t.waste_pct+"%","Order 10–12% extra tile.",["waste"]);
 const grid={};
 for(const [axis,span,unit] of [["width",w,t.width_mm],["dry",dry,t.height_mm],["shower",depth,t.height_mm],["length",l,t.width_mm],["height",h,t.height_mm]]) {
    const row=grid[axis]=gridRow(span,unit,t.grout_mm,t.layout);
    check("TILE_SLIVER",minimum(row.min,60),mm(row.min),"Centre the module to leave at least 60 mm at both edges.",["layout","module"],axis);
 }
 m.floor_m2=w*l/1e6;m.walls_m2=2*(w+l)*h/1e6-t.wall_openings_m2;
 m.net_area_m2=m.floor_m2+m.walls_m2;m.order_area_m2=m.net_area_m2*(1+t.waste_pct/100);
 m.min_cut_mm=Math.min(...Object.values(grid).map(a=>a.min));
 m.tile_count=Math.ceil(m.order_area_m2*1e6/(t.width_mm*t.height_mm)-1e-10);
 m.boxes=Math.ceil(m.tile_count/t.pieces_per_box);
 return finish({grid,dryZone,showerZone});
}
function checklist(s,r){
 return {status:r.passed?"PASS":"CLASH",blocking_checks:r.issues.map(c=>c.code),hours:s.ponding.hours,test_level_mm:s.ponding.level_mm,
   volume_l:r.metrics.ponding_l,static_head_mm:r.metrics.static_head_mm,freeboard_mm:r.metrics.freeboard_mm,
   steps:["Confirm membrane cure, permitted loading and water containment.","Check niche, upturns, penetrations and threshold seals.",
     "Plug both traps and verify the plugs. Record start level and time.","Record the end level and time, evaporation reference and any leakage.",
     "Drain under supervision and inspect both falls."],start_reading_mm:null,end_reading_mm:null,observations:""};
}
function setup(){
 const button=element("button");button.type="button";button.id="checklist";button.textContent="Ponding checklist";
 button.addEventListener("click",()=>{const s=read();save(JSON.stringify(checklist(s,evaluate(s)),null,2)+"\n","ponding-checklist.json","application/json");});
 $("export").before(button);
}
function draw(d,v,s,r,has) {
 const {box,line,poly,path,text,circle,title,dim,vdim,arrow}=d;
 const {metrics:m,grid:g,dryZone,showerZone}=r;
 const W=v.width,L=v.length,D=L-v.shower;
 const k=Math.min(292/W,360/L),x=208-W*k/2,y=91+(360-L*k)/2;
 const plan=(a,b)=>[x+k*a,y+k*(L-b)];
 line(399,12,399,512,"#c6d1d0");
 title(14,28,"01   DRAINAGE PLAN");text(384,28,"mm","end",muted,13);
 const gridX=(left,right,top,bottom,grid,unit)=>{
   for(const t of grid.joints)line(left+t*unit,top,left+t*unit,bottom,"#9db3b5",.9);
   if(grid.last<60)box(right-Math.max(3,grid.last*unit),top,Math.max(3,grid.last*unit),bottom-top,"#f2a68e",bad);
 };
 const gridY=(left,right,top,bottom,grid,unit)=>{
   for(const t of grid.joints)line(left,bottom-t*unit,right,bottom-t*unit,"#9db3b5",.9);
   if(grid.last<60)box(left,top,right-left,Math.max(3,grid.last*unit),"#f2a68e",bad);
 };
 function colour(a){return a.limited?bad:accent;}
 for(const [name,zone,low,length,calcs] of [["dry",s.dry,0,D,dryZone],["shower",s.shower,D,v.shower,showerZone]]){
   const top=plan(0,low+length)[1],bottom=plan(0,low)[1],right=x+k*W;
   const warning=calcs.limited;
   box(x,top,W*k,length*k,warning?"#fff0e8":low?"#dcf0f3":"#f4f8f7",ink,1.25);
   gridX(x,right,top,bottom,g.width,k);gridY(x,right,top,bottom,g[name],k);
   const [tx,ty]=plan(zone.x_mm??W/2,low+(zone.y_mm??length));
   const levels=[.2,.4,.6,.8],color=colour(calcs);
   if(zone.drain==="linear"){
     for(const f of levels)line(x,ty+f*k*length,right,ty+f*k*length,color,1,dash);
     for(const f of [.25,.75])arrow(x+W*k*f,bottom-8,x+W*k*f,top+13,color);
     box(x+1,top+1,W*k-2,6,ink,ink);
     for(let i=x+4;i<right-3;i+=7)line(i,top+2,i,top+6,paper,.8);
   }else{
     const corners=[[x,top],[right,top],[right,bottom],[x,bottom],[x,top]];
     for(const f of levels)poly(corners.map(([a,b])=>[tx+f*(a-tx),ty+f*(b-ty)]),color,"none",1,dash);
     for(const [a,b] of corners.slice(0,4))arrow(tx+.87*(a-tx),ty+.87*(b-ty),tx+.29*(a-tx),ty+.29*(b-ty),color);
     box(tx-10,ty-10,20,20,paper,ink,1.25);
     circle(tx,ty,5,"none",color,2);circle(tx,ty,1.8,ink,"none");
   }
   const band=name==="dry"&&v.flat;
   if(band) {
     const q=cornersAt=>[[x,top],[right,top],[right,bottom],[x,bottom],[x,top]].map(([a,b])=>[tx+cornersAt*(a-tx),ty+cornersAt*(b-ty)]);
     for(const f of [.5,.75])poly(q(f),bad,"none",2);
   }
   vdim(x-15,top,bottom,fmt(length));
   const nameText=name==="dry"?"DRY":"SHOWER";
   box(x+5,bottom-24,68,20,paper,"none");text(x+10,bottom-9,nameText,"start",color,13,true);
 }
 const sinkEdge=plan(0,D)[1];
 line(x,sinkEdge,x+W*k,sinkEdge,has("SHOWER_DROP")?bad:ink,2);
 const seatColour=has("SEAT_BACKING","SEAT_HEIGHT","SEAT_RATING","SEAT_LEGROOM")?bad:ink;
 const seatW=510*k,seatX=x+k*W/2-seatW/2;
 box(seatX,y+10,seatW,v.deployed*k,paper,seatColour,1.3,{"stroke-dasharray":"4 2"});
 for(let j=1;j<5;j++)line(seatX+seatW*j/5,y+13,seatX+seatW*j/5,y+7+v.deployed*k,seatColour,.8);
 line(x+(W-850)*k/2,y+L*k,x+(W+850)*k/2,y+L*k,has("WATER_STOP","MEMBRANE_THRESHOLD")?bad:ink,5);
 dim(x,x+W*k,y-14,fmt(W));
 text(208,478,"Door stop "+mm(v.step)+"   /   recess "+mm(v.drop),"middle",has("WATER_STOP","SHOWER_DROP")?bad:ink,13);
 text(208,504,"Dashed contours · arrows to traps","middle",muted,13);
 // Section along each trap centreline. Draw the exact station elevations.
 title(417,28,"02   WATER TEST");text(822,28,v.hours+" h","end",muted);
 const X=a=>438+360*a/L,Z=a=>119-1.4*a;
 const section=(zone,calc,end,drop)=>{
    const a=zone.drain==="linear"?end:end-zone.y_mm;
    const start=end-(zone===s.dry?D:v.shower), base=-drop-zone.fall_mm;
    const left=calc.profile.map(([f,rise])=>[X(a-(a-start)*f),Z(base+rise)]).reverse();
    const right=zone.drain==="linear"?[]:calc.profile.slice(1).map(([f,rise])=>[X(a+(end-a)*f),Z(base+rise)]);
    return [...left,...right];
 };
 const dry=section(s.dry,dryZone,D,0),wet=section(s.shower,showerZone,L,v.drop);
 poly([[438,Z(v.water)],...dry,...wet,[798,Z(v.water)]],"none","#c6e6ee");
 line(438,Z(v.water),798,Z(v.water),has("OVERTOP")?bad:accent,1.5);
 poly(dry,colour(dryZone),"none",2.2);poly(wet,colour(showerZone),"none",2.2);
 line(X(D),119,X(D),Z(-v.drop),ink,1.7);box(427,Z(v.step),11,1.4*v.step,ink,ink);
 const waterLabel="Test level +"+fmt(v.water);
 text(446,59,waterLabel,"start",accent,13);text(817,59,"Head "+fmt(m.static_head_mm),"end",muted,13);
 text((X(0)+X(D))/2,164,"FT −"+fmt(v.dryFall),"middle",colour(dryZone),14,true);
 text((X(D)+X(L))/2,232,"Drain −"+fmt(v.drop+v.wetFall),"middle",colour(showerZone),14,true);
 text(424,232,"Z × "+fmt(1.4*L/360),"start",muted,12);
 line(415,250,823,250,"#cad5d3");
 title(417,278,"03   WALL COURSES + SEAT");
 const unit=Math.min(157/W,165/v.height),w=W*unit,h=v.height*unit;
 const left=445+(157-w)/2,floor=467;
 box(left,floor-h,w,h,"#f7f8f6",ink);
 box(left,floor-v.splash*unit,w,v.splash*unit,has("MEMBRANE_SPLASH")?"#f7ddd3":"#d8edf1","none");
 gridX(left,left+w,floor-h,floor,g.width,unit);gridY(left,left+w,floor-h,floor,g.height,unit);
 vdim(left-10,floor-h,floor,fmt(v.height));
 line(left,floor-v.splash*unit,left+w,floor-v.splash*unit,has("MEMBRANE_SPLASH")?bad:accent,1.7);
 const nw=Math.min(600*unit,w*.6);
 box(left+(w-nw)/2,floor-1350*unit,nw,330*unit,paper,has("MEMBRANE_NICHE")?bad:ink,1.4);
 text(523,501,"Splash "+mm(v.splash),"middle",has("MEMBRANE_SPLASH")?bad:accent,13);
 const q=Math.min(160/(v.heightSeat+v.deployed),162/v.screen),sx=637,base=467-v.heightSeat*q,end=sx+Math.min(v.screen,v.shower)*q;
 line(sx,300,sx,467,ink,2);line(sx,467,813,467,ink,2);
 line(end,302,end,467,accent,1.6,dash);
 box(sx,base,v.deployed*q,7,"#d9c29c",seatColour,1.5);
 box(sx,base-Math.min(92,v.deployed*q),v.folded*q,Math.min(92,v.deployed*q),"none",seatColour,1,{"stroke-dasharray":"3 3"});
 poly([[sx,base+35],[sx+v.deployed*q*.6,base+7],[sx,base+7]],seatColour,"none",1.6);
 vdim(sx-9,base,467,fmt(v.heightSeat),seatColour);
 dim(sx+v.deployed*q,end,base-15,fmt(m.legroom_mm),has("SEAT_LEGROOM")?bad:ink);
 text(726,501,"Seat "+v.rating+" kg","middle",seatColour,13);
 const least=zone=>ratio(Math.min(...zone.runs.map(run=>run.valley)));
 return {note:"Shallowest paths · floor trap (FT) "+least(dryZone)+" · shower "+least(showerZone)+". Net tile area "+m.net_area_m2.toFixed(2)+" m² · order "+m.order_area_m2.toFixed(2)+" m² including "+v.waste+"% waste. "+s.tile.pieces_per_box+" pieces per box.",
   readings:[["Water test",fmt(m.ponding_l)+" L","FLOOD_COVER","OVERTOP","TEST_DURATION"],["Freeboard",mm(m.freeboard_mm),"OVERTOP","WATER_STOP"],
     ["Narrowest cut",mm(m.min_cut_mm),"TILE_SLIVER"],["Order",m.boxes+" boxes","WASTE"]]};
}
