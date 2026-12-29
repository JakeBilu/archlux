// Keep the exported drawings in the same units as the command-line review sheets.
const sheetInk="#153633",sheetRule="#b9cbc6",sheetTeal="#126456",sheetRed="#9b2e16",sheetBlue="#235d89";
function siteReceipt(a,details){
 const result=screened(a,details);
 if(result.passed&&result.warnings.length)result.status="WARN";
 return result;
}
function siteSheet(code,name,result,space,width,height,full=true){
 const w=dec(width),h=dec(height),unit=full?"mm":"",caption=code+" / "+name+" / "+result.status;
 const color=result.status==="PASS"?sheetTeal:sheetRed;
 const xml=v=>String(v).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#x27;");
 const parts=[`<svg xmlns="${space}" width="${w}${unit}" height="${h}${unit}" viewBox="0 0 ${w} ${h}" role="img" font-family="Arial, sans-serif">`,
  `<title>${xml(caption)}</title>`,`<desc>${screeningNote}</desc>`,'<rect width="100%" height="100%" fill="#FFFFFF"/>'];
 const text=(x,y,value,size=15,c=sheetInk,anchor="start",extra="")=>parts.push(
  `<text x="${dec(x)}" y="${dec(y)}" font-size="${size}" fill="${c}" text-anchor="${anchor}" ${extra}>${xml(value)}</text>`);
 const line=(x,y,u,v,c=sheetInk,t=1,extra="")=>parts.push(
  `<path d="M${dec(x)} ${dec(y)} L${dec(u)} ${dec(v)}" stroke="${c}" stroke-width="${t}" ${extra}/>`);
 const box=(x,y,a,b,fill,c=sheetInk,t=1,extra="")=>parts.push(
  `<rect x="${dec(x)}" y="${dec(y)}" width="${dec(a)}" height="${dec(b)}" fill="${fill}" stroke="${c}" stroke-width="${t}" ${extra}/>`);
 const circle=(x,y,r,fill,c,t=1,extra="")=>parts.push(
  `<circle cx="${dec(x)}" cy="${dec(y)}" r="${dec(r)}" fill="${fill}" stroke="${c}" stroke-width="${t}" ${extra}/>`);
 return {caption,color,text,line,box,circle,finish:()=>parts.join("\n")+"\n</svg>\n"};
}
