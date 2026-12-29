const dec=n=>n==null?"N/A":String(Math.sign(n)*Math.floor(Math.abs(n)*1000+.5)/1000);
const sum=values=>values.reduce((a,b)=>a+b,0);
const signed=(value,unit)=>value===null?"N/A":dec(value)+" "+unit;
function screened(a,extra){
 const r=a.finish(extra);
 r.status=r.passed?"PASS":"HOLD";
 for(const c of r.checks)c.status=c.ok?"PASS":"HOLD";
 return r;
}
function safetyTable(report,note){
 tableView(schedule(report),note);
}
function optionList(values,suffix=""){return values.map(v=>[v,v+suffix]);}
