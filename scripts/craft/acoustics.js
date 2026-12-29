const copy={
 heading:"Read the octave curve",
 info:"The shaded band is the room target. The solid curve is the selected equation. Apply the minimum mix to add a mathematically feasible combination on the west wall, floor and north wall. The surface sliders describe the starting condition.",
 limits:"Illustrative absorption spectra and isolation ratings depend on construction and mounting. The speech proxy and area-weighted partition estimate are screening tools. Verify with field measurements and certified assemblies.",
 pass:"All six octave bands meet the selected target. Both wall pairs and the partition pass the screening checks."
};
const wallChoices=[["plasterboard","Plasterboard"],["concrete","Concrete"],["laminated_glass","Laminated glass"]];
const groups=[
 ["Room and target",true,[
   ["use","Room use","bedroom",[["bedroom","Bedroom"],["living","Living"],["dining","Dining"],["office","Office"],
     ["boardroom","Boardroom"],["training","Training stage"],["media","Home media"],["podcast","Podcast corner"]]],
   ["method","Governing equation","eyring",[["eyring","Eyring"],["sabine","Sabine"]]],
   ["width","Width",5400,[4800,9500,100]],["depth","Length",4600,[4400,9000,100]],["height","Ceiling",3000,[2800,7200,100]]
 ]],
 ["Treatment areas",true,[
   ["curtain","Velvet · west wall",7,[0,12,.1],"m²"],["slats","PET slats · north wall",11,[0,13,.1],"m²"],
   ["rug","Rug · floor",6,[0,21,.1],"m²"],["sofa","Exposed upholstery",3,[0,12,.1],"m²"],
   ["apply","Apply minimum RT60 mix",false]
 ]],
 ["Partition and door",true,[
   ["wall","Partition","drywall",[["drywall","Drywall · 45"],["brick","Brick · 50"],["glass_10mm","10 mm glass · 33"],["acoustic_pvb_12_76","12.76 mm acoustic PVB · 38"]]],
   ["door","Door assembly","acoustic_pvb_12_76",[["glass_10mm","10 mm glass · 33"],["acoustic_pvb_12_76","12.76 mm acoustic PVB · 38"],
       ["solid_door","Solid leaf · 35"],["acoustic_door","Acoustic set · 42"]]],
   ["gap","Door undercut",15,[0,35,.5]],["seal","Drop seal engaged",true],["residual","Seal residual",.5,[0,3,.1]],
   ["flank","Additional bypass",0,[0,12000,100],"mm²"],["privacy","Isolation target",35,[25,50,1],"dB"]
 ]],
 ["Finishes and speech",false,[
   ["floor","Floor","timber_parquet",[["timber_parquet","Timber parquet"],["porcelain","Porcelain tile"],["concrete","Concrete"]]],
   ["ceiling","Ceiling","plasterboard",[["plasterboard","Plasterboard"],["concrete","Concrete"],["microperforated_ceiling","Micro-perforated ceiling"]]],
   ["west","West wall","laminated_glass",wallChoices],["north","North wall","plasterboard",wallChoices],
   ["east","East wall","concrete",wallChoices],["south","South wall","concrete",wallChoices],
   ["speech","Speech level",65,[45,85,1],"dBA"],["background","Background",35,[20,75,1],"dBA"]
 ]]
];
const faults={floor:"porcelain",curtain:0,slats:0,rug:0,sofa:0,seal:false,gap:15};
const finishes=["velvet_drapery","rug","pet_slats"],pairs=[["north","south"],["east","west"]],eps=1e-8;
function measurements(base,v){
 const s=structuredClone(base);
 Object.assign(s.room,{use:v.use,width_mm:v.width,length_mm:v.depth,height_mm:v.height});
 s.method=v.method;s.speech_dba=v.speech;s.background_dba=v.background;
 for(const face of Object.keys(s.faces))s.faces[face]=v[face];
 [v.curtain,v.slats,v.rug].forEach((n,i)=>s.patches[i].area_m2=n);s.sofa_m2=v.sofa;
 Object.assign(s.partition,{wall:v.wall,target_stc:v.privacy,flanking_mm2:v.flank});
 Object.assign(s.partition.door,{material:v.door,undercut_mm:v.gap,drop_seal:v.seal,residual_mm:Math.min(v.gap,v.residual)});
 if(v.apply){
   const solution=roomModel(s).mix;
   if(solution)for(const [i,key] of finishes.entries())s.patches.push({face:s.treatment_faces[key],material:key,area_m2:solution[i]});
 }
 return s;
}
const sum=a=>a.reduce((x,y)=>x+y,0);
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
function minimumMix(rules){
 if(rules.every(([a,b])=>b>=-eps))return [0,0,0];
 let best=null;
 for(let i=0;i<rules.length;i++)for(let j=i+1;j<rules.length;j++)for(let k=j+1;k<rules.length;k++){
   const [a,d]=rules[i],[b,e]=rules[j],[c,f]=rules[k];
   const bc=cross(b,c),det=dot(a,bc);
   if(Math.abs(det)<1e-12)continue;
   const ca=cross(c,a),ab=cross(a,b),x=[0,1,2].map(n=>(d*bc[n]+e*ca[n]+f*ab[n])/det);
   if(Math.min(...x)<-eps||best&&sum(x)>=sum(best)-eps)continue;
   if(rules.every(([a,b])=>dot(a,x)<=b+eps))best=x.map(v=>Math.max(0,v));
 }
 return best;
}
function roomModel(s){
 const [w,d,h]=[s.room.width_mm,s.room.length_mm,s.room.height_mm].map(x=>x/1000);
 const surfaces={floor:w*d,ceiling:w*d,north:w*h,south:w*h,east:d*h,west:d*h},available={...surfaces};
 const S=sum(Object.values(surfaces)),V=w*d*h,[low,high]=limits[s.room.use],energies={};
 for(const patch of s.patches)available[patch.face]-=patch.area_m2;
 for(const face of Object.keys(s.faces)){
   const parts=s.patches.filter(p=>p.face===face);
   energies[face]=bands.map((_,i)=>Math.max(0,available[face])*alpha[s.faces[face]][i]+sum(parts.map(row=>row.area_m2*alpha[row.material][i])));
 }
 const curves={sabine:[],eyring:[]},rules=[];
 const replace=finishes.map(key=>s.treatment_faces[key]);
 for(const [i,hz] of bands.entries()){
   const boundary=sum(Object.values(energies).map(e=>e[i])),extra=s.sofa_m2*alpha.upholstered_sofa[i];
   curves.sabine.push(.161*V/(boundary+extra));
   curves.eyring.push(.161*V/(-S*Math.log1p(-boundary/S)+extra));
   const need=seconds=>{
     const value=.161*V/seconds-extra;
     return s.method==="sabine"||value<0?value:-S*Math.expm1(-value/S);
   };
   const change=finishes.map((key,j)=>alpha[key][i]-alpha[s.faces[replace[j]]][i]);
   rules.push([change.map(x=>-x),boundary-need(high)],[change,need(low)-boundary]);
 }
 for(const face of new Set(replace))rules.push([replace.map(f=>Number(f===face)),Math.max(0,available[face])]);
 const individual=[];
 for(const [i,key] of finishes.entries()){
   rules.push([[0,1,2].map(j=>-Number(i===j)),0]);
   let lower=0,upper=Math.max(0,available[replace[i]]),ok=true;
   for(const [a,b] of rules){
     if(Math.abs(a[i])<1e-12)ok&&=b>=-eps;
     else if(a[i]<0)lower=Math.max(lower,b/a[i]);else upper=Math.min(upper,b/a[i]);
   }
   individual.push(ok&&lower<=upper+eps?lower:null);
 }
 const mid=face=>sum(energies[face].slice(2,5))/(3*surfaces[face]);
 const flutter=pairs.map(pair=>Math.max(...pair.map(mid))<.15-eps);
 const times=curves[s.method],noise=1/(1+10**(-(s.speech_dba-s.background_dba)/10));
 const proxy=[];
 for(const rt of times.slice(2))for(const f of modulation){
   const mod=noise/Math.hypot(1,2*Math.PI*f*rt/13.8);
   const level=10*Math.log10(Math.max(1e-12,mod)/Math.max(1e-12,1-mod));
   proxy.push(Math.max(0,Math.min(1,(level+15)/30)));
 }
 return {curves,low,high,V,S,flutter,times,individual,mix:minimumMix(rules),proxy:sum(proxy)/proxy.length};
}
function evaluate(s){
 const {check,metrics:m,warnings,finish}=audit(),room=roomModel(s);
 const {curves,low,high,V,S,flutter,times,mix,proxy}=room;
 for(const [i,hz] of bands.entries())check("RT60_BAND",times[i]>=low-eps&&times[i]<=high+eps,times[i].toFixed(3)+" s",
   "Keep each "+s.method+" band in the "+low.toFixed(2)+"–"+high.toFixed(2)+" s range.",["curtain","slats","rug","ceiling"],hz+" Hz");
 for(const [i,pair] of pairs.entries())check("FLUTTER_PAIR",!flutter[i],flutter[i]?"Hard pair":"Treated",
  "Break the hard parallel reflection path on at least one face.",[...pair,i?"curtain":"slats"],pair.join(" / "));
 if(["office","boardroom","training"].includes(s.room.use))check("SPEECH_PROXY",minimum(proxy,.6),proxy.toFixed(3),
   "Improve speech clarity with a lower noise floor or shorter decay.",["speech","background"]);
 Object.assign(m,{volume_m3:V,boundary_m2:S,target_low_s:low,target_high_s:high,rt60_min_s:Math.min(...times),
   rt60_max_s:Math.max(...times),sti_proxy:proxy,flutter_count:flutter.filter(Boolean).length});
 const p=s.partition,d=p.door,A=p.width_mm*p.height_mm,a=d.width_mm*d.height_mm;
 const leak=d.width_mm*(d.drop_seal?d.residual_mm:d.undercut_mm),flank=p.flanking_mm2;
 const transmitted=(A-a-flank)*10**(-ratings[p.wall]/10)+(a-leak)*10**(-ratings[d.material]/10)+leak+flank;
 m.composite_stc=-10*Math.log10(transmitted/A);m.wall_stc=ratings[p.wall];m.partition_loss_db=m.wall_stc-m.composite_stc;
 m.open_leak_mm2=leak+flank;m.undercut_leak_mm2=leak;
 check("PARTITION_PRIVACY",minimum(m.composite_stc,p.target_stc),m.composite_stc.toFixed(2)+" dB","Review the leaf, threshold and bypass area.",
   ["wall","door","gap","seal","flank","privacy"]);
 m.treatment_m2=mix?sum(mix):null;
 if(!mix)warnings.push("These three finishes cannot meet every band simultaneously on the selected faces. Review the base finishes.");
 return finish({room});
}

function draw(d,v,s,r,has){
 const {title,line,box,circle,poly,text,arrow}=d,{room:q,metrics:m}=r;
 const grey="#c8d3ce",soft="#e0efea",peach="#ffe6d8",blue="#00736a";
 title(14,27,"01   OCTAVE DECAY");
 text(514,27,q.low.toFixed(2)+"–"+q.high.toFixed(2)+" s","end",muted,14,true);
 line(533,10,533,515,grey);
 const limit=Math.ceil(Math.max(q.high*1.2,...q.curves.eyring,...q.curves.sabine)*5)/5;
 const X=i=>65+i*84,Y=x=>262-x/limit*195;
 box(58,Y(q.high),441,Y(q.low)-Y(q.high),soft,"none");
 for(let i=0;i<=4;i++){
   const t=i*limit/4;
   line(58,Y(t),499,Y(t),grey,.8);
   text(48,Y(t)+4,t.toFixed(2),"end",muted,12);
 }
 text(15,53,"s","start",muted,12,true);
 for(const y of [q.low,q.high])line(58,Y(y),499,Y(y),good,1,"3 4");
 for(const [i,hz] of bands.entries()){
   line(X(i),262,X(i),266,ink);
   text(X(i),283,hz<1000?hz:hz/1000+"k","middle",muted,13);
 }
 text(518,283,"Hz","end",muted,12);
 for(const method of ["sabine","eyring"]){
   const on=method===v.method,col=method==="sabine"?accent:blue;
   const points=q.curves[method].map((t,i)=>[X(i),Y(t)]);
   poly(points,col,"none",on?2.8:1.55,on?"":dash);
   for(const [i,[x,y]] of points.entries()){
     const time=q.curves[method][i],mark=on&&!between(time,q.low-1e-8,q.high+1e-8)?bad:col;
     circle(x,y,on?4.5:3,on?mark:paper,on?paper:col,1.2);
   }
   const xx=method==="sabine"?53:202;
   line(xx,309,xx+28,309,col,on?2.8:1.6,on?"":dash);
   text(xx+34,314,method==="sabine"?"Sabine":"Eyring","start",col,13,true);
 }
 text(502,314,"Selected · "+v.method,"end",ink,12);
 line(13,333,514,333,grey);
 title(14,359,"02   OPPOSING WALLS");
 const sx=32,sy=379,k=Math.min(188/v.width,118/v.depth),w=v.width*k,h=v.depth*k;
 box(sx,sy,w,h,"#f4f6f6",ink,1.3);
 const additions=s.patches.slice(3);
 const installed=key=>sum(s.patches.filter(p=>p.material===key).map(p=>p.area_m2));
 const length=(key,dim)=>Math.min(dim,k*installed(key)*1e6/v.height);
 const rug=installed("rug")*k*k;
 const fraction=Math.sqrt(rug/(w*h));
 if(fraction>0)box(sx+w*(1-fraction)/2,sy+h*(1-fraction)/2,w*fraction,h*fraction,"#e0d6c6","#b4a285");
 line(sx,sy,sx+length("pet_slats",w),sy,blue,6);
 line(sx,sy,sx,sy+length("velvet_drapery",h),accent,6);
 for(let j=0;j<2;j++){
   const col=q.flutter[j]?bad:good;
   if(j===0){arrow(sx+w*.45,sy+8,sx+w*.45,sy+h-8,col);arrow(sx+w*.55,sy+h-8,sx+w*.55,sy+8,col);}
   else{arrow(sx+9,sy+h*.43,sx+w-9,sy+h*.43,col);arrow(sx+w-9,sy+h*.57,sx+9,sy+h*.57,col);}
   text(252,394+31*j,j?"East / West":"North / South","start",ink,13);
   text(510,394+31*j,q.flutter[j]?"HARD PAIR":"TREATED","end",col,13,true);
 }
 text(252,466,"Speech proxy","start",muted,13);
 text(510,466,q.proxy.toFixed(3),"end",has("SPEECH_PROXY")?bad:ink,15,true);
 text(252,495,fmt(q.V)+" m³ · "+fmt(q.S)+" m²","start",muted,13);
 title(550,27,"03   ADDED TREATMENT");
 const labels=["Velvet","Rug","PET slats"];
 const applied=additions.length===3;
 const solution=applied?additions.map(a=>a.area_m2):q.mix;
 text(553,58,"Finish","start",muted,13);text(720,58,"Alone","end",muted,13);text(822,58,applied?"Applied":"Mix","end",muted,13);
 for(const [i,label] of labels.entries()){
   const y=89+i*31;
   text(553,y,label,"start",ink,13,true);
   text(720,y,applied||q.individual[i]===null?"—":q.individual[i].toFixed(2),"end",muted,13);
   text(822,y,solution?solution[i].toFixed(2):"—","end",solution?accent:bad,14,true);
 }
 line(549,165,824,165,grey);
 text(552,190,applied?"Installed":solution?"Minimum mix":"No feasible mix","start",solution?ink:bad,14,true);
 text(821,190,solution?sum(solution).toFixed(2)+" m²":"Review","end",solution?accent:bad,14,true);
 text(553,217,"Areas in m² · — = unavailable","start",muted,12);
 line(549,234,824,234,grey);title(550,263,"04   DOOR LEAKAGE");
 const risk=has("PARTITION_PRIVACY"),col=risk?bad:good,base=416,space=v.gap*1.65;
 box(571,290,42,base-290-space,"#e5ddd0",ink,1.4);
 box(557,base,121,9,"#c2cfcd");
 if(v.seal)box(583,base-space,16,space-Math.min(v.gap,v.residual)*1.65,good,good);
 else if(v.gap)box(571,base-space,42,space,peach,"none");
 if(m.undercut_leak_mm2>0)arrow(555,base-Math.min(v.gap,v.seal?v.residual:v.gap)*.825,637,base-Math.min(v.gap,v.seal?v.residual:v.gap)*.825,col);
 text(653,305,"Wall "+m.wall_stc+" STC","start",muted,13);
 text(653,333,"Gap "+mm(v.gap),"start",ink,13);
 text(653,361,v.seal?"Seal engaged":"Open gap","start",v.seal?good:bad,13,true);
 text(653,389,"Leak "+m.open_leak_mm2.toFixed(0)+" mm²","start",muted,13);
 text(551,459,"Composite estimate","start",muted,13);
 text(823,459,m.composite_stc.toFixed(2)+" dB","end",col,14,true);
 text(551,493,"Threshold detail enlarged","start",muted,12);
 $("residual").disabled=!v.seal;
 return {note:"The mix replaces base finishes and solves all six RT60 limits together. Flutter and speech privacy are checked separately. "+
   (applied?"The calculation includes the added areas.":v.apply?"No feasible mix for these surfaces.":"Select Apply minimum RT60 mix to preview it."),
  readings:[["Peak RT60",m.rt60_max_s.toFixed(2)+" s","RT60_BAND"],["Flutter pairs",m.flutter_count,"FLUTTER_PAIR"],
    ["STI proxy",m.sti_proxy.toFixed(2),"SPEECH_PROXY"],["Composite",m.composite_stc.toFixed(1)+" dB","PARTITION_PRIVACY"]]};
}
