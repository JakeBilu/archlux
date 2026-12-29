const rad=Math.PI/180;
// Keep half-way percentages consistent with Python's round-to-even score.
function scoreText(value){
 const n=value*10,lo=Math.floor(n);
 return ((n-lo===.5&&lo%2===0?lo:Math.round(n))/10).toFixed(1);
}
function initialConfig(scenario){
 const values=Object.fromEntries(scenario.controls.map(c=>[c.id,c.initial]));
 values.cassette=scenario.manifest.rooms[4].gates.G43.unit.x_mm;
 values.hood=scenario.manifest.rooms[2].coordination.hood_ducts_mm[0][2];
 return values;
}
function readiness(data,preset,config){
 const source=data.presets[preset],{manifest,matrix,rooms}=structuredClone(source);
 const result=(gate,index)=>matrix.find(r=>r.gate===gate).results.find(r=>r.room_id===rooms[index].id);
 for(const control of source.controls){
   const {index,gate,path}=control,chosen=control.options[config[control.id]];
   let target=manifest.rooms[index].gates[gate];
   for(const field of path.slice(0,-1))target=target[field];
   target[path.at(-1)]=chosen.value;
   Object.assign(result(gate,index),chosen.record);
 }
 const shared=manifest.rooms[4].gates,unit=shared.G43.unit;
 const [duct]=manifest.rooms[2].coordination.hood_ducts_mm,[beam]=manifest.rooms[2].coordination.beams_mm;
 const thick=duct[5]-duct[2];duct[2]=config.hood;duct[5]=config.hood+thick;
 const overlap=Math.min(...[0,1,2].map(i=>Math.min(duct[i+3],beam[i+3])-Math.max(duct[i],beam[i])));
 function coordinate(record,changes){
   for(const row of record.measurements){
     const change=changes[row.code];
     if(change)[row.observed,row.passed]=change;
   }
   record.issues=record.measurements.filter(m=>!m.passed).map(({code,target,message})=>({code,target,message}));
   record.status=record.issues.length?"HOLD":"PASS";
 }
 coordinate(result("G45",2),{HOOD_BEAM:[overlap,overlap<=0]});
 result("G45",2).evidence="Duct "+(overlap>0?"overlap ":"clearance ")+Math.abs(overlap).toFixed(1)+" mm";
 const ceiling=result("G45",4),fan=shared.G41.fans[0],cove=shared.G37;
 unit.x_mm=shared.G43.drain.route_mm[0][0]=config.cassette;
 const gap=Math.min(unit.x_mm,cove.span_mm-unit.x_mm)-unit.width_mm/2-cove.cove.shelf_mm;
 const distance=Math.hypot(Math.max(0,Math.abs(unit.x_mm-fan.x_mm)-unit.width_mm/2),
    Math.max(0,Math.abs(unit.y_mm-fan.y_mm)-unit.depth_mm/2))-fan.radius_mm;
 const active=[0,1,2,3].filter(i=>throwHits(unit,fan,unit.yaw_deg+90*i));
 const strobe=result("G41",4).issues.some(f=>f.code==="FAN_STROBE");
 coordinate(ceiling,{
   CASSETTE_COVE:[gap,gap>=-1e-9],CASSETTE_FAN:[Number(distance.toFixed(6)),distance>=-1e-9],
   SHARED_FAN_THROW:[active,!active.length],SHARED_FAN_STROBE:[strobe,!strobe]
 });
 ceiling.evidence="Smallest plan clearance "+Math.min(distance,gap).toFixed(1)+" mm";
 const checks=[],warnings=[],violations=[],counts={PASS:0,WARN:0,HOLD:0,NA:0};
 let total=0;
 for(const row of matrix){
   const rows=row.results;
   row.status=!rows.length?"NA":rows.some(r=>r.status==="HOLD")?"HOLD":rows.some(r=>r.status==="WARN")?"WARN":"PASS";
   counts[row.status]++;
   for(const r of rows){
     const where=r.room_id+" / "+row.gate;
     for(const w of r.warnings)warnings.push(where+" · "+w);
     checks.push({code:row.gate,target:r.room_id,passed:!r.issues.length,observed:r.issues.length,threshold:0,message:row.title});
     for(const issue of r.issues)violations.push({code:issue.code,target:where+" / "+issue.target,passed:false,observed:null,threshold:0,message:issue.message});
     total+=r.checks;
   }
 }
 const n=matrix.length-counts.NA;
 const status=violations.length?"HOLD":warnings.length?"WARN":"PASS";
 const report={gate:"G45",project:data.titles[preset],version:data.version,passed:!violations.length,status,rooms,matrix,checks,
   violations,violation_count:violations.length,warnings,metrics:{room_count:rooms.length,gates_run:n,counts,
   score_pct:100*(counts.PASS+.5*counts.WARN)/n,check_count:total}};
 return {manifest,report,gap,distance,strobe,overlap,active,duct,beam};
}

function reportHTML(data,report){
 const esc=t=>String(t).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#x27;");
 const badge=status=>'<span class="status '+esc(status)+'">'+esc(status)+'</span>';
 const rows=[],notes=[],m=report.metrics;
 for(const row of report.matrix){
   const evidence=[];
   for(const r of row.results){
     const tag=esc(r.room_id+" "+r.room);
     evidence.push(tag+" · "+esc(r.evidence));
     for(const i of r.issues)notes.push("<li><b>"+tag+" · "+row.gate+" · "+esc(i.code)+"</b> "+esc(i.message)+"</li>");
     for(const w of r.warnings)notes.push("<li><b>"+tag+" · "+row.gate+"</b> "+esc(w)+"</li>");
   }
   rows.push('<tr><th scope="row">'+row.gate+"</th><td>"+esc(row.title)+"</td><td>"+badge(row.status)+"</td><td>"+(evidence.join("<br>")||"Outside the declared scope")+"</td></tr>");
 }
 const findings=notes.length?"<ul>"+notes.join("")+"</ul>":"<p>No open findings in the declared scope.</p>";
 return `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pre-construction readiness · ArchLux v${data.version}</title>
<style>${data.reportStyle}</style></head>
<body><main>
<p class="kicker">ARCHLUX / PRE-CONSTRUCTION READINESS / V${data.version}</p>
<h1>${esc(report.project)}</h1>
<div class="summary">${badge(report.status)} <b>${scoreText(m.score_pct)}%</b>
<span>${m.room_count} spaces</span><span>${m.gates_run} active gates</span>
<span>Findings · ${report.violation_count}</span><span>Warnings · ${report.warnings.length}</span></div>
<div class="scroll" tabindex="0" role="region" aria-label="Readiness results">
<table><thead><tr><th scope="col">Gate</th><th scope="col">Discipline</th>
<th scope="col">Status</th><th scope="col">Space and measurement</th></tr></thead>
<tbody>${rows.join("")}</tbody></table></div>
<h2>Review before issue</h2>${findings}
<footer>${data.reportNote} NA means the discipline was outside the supplied scope.</footer>
</main></body></html>
`;
}
