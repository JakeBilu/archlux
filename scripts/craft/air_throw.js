function throwHits(u,obj,yaw){
 const x=obj.x_mm-u.x_mm,y=obj.y_mm-u.y_mm;
 let dz=u.z_mm-obj.z_mm,lo=u.down_deg-u.vertical_deg/2,hi=u.down_deg+u.vertical_deg/2;
 let a=0,b=u.throw_mm;
 if(dz<0){[lo,hi]=[-hi,-lo];dz=-dz;}
 if(!dz){if(lo>0||hi<0)return false;}
 else{
   if(hi<=0||lo>=90)return false;
   a=hi>=90?0:dz/Math.tan(rad*hi);
   if(lo>0)b=Math.min(b,dz/Math.tan(rad*lo));
   if(a>b+1e-8)return false;
 }
 const d=Math.hypot(x,y),t=Math.atan2(y,x)-yaw*rad;
 const delta=Math.max(0,Math.abs(Math.atan2(Math.sin(t),Math.cos(t)))-u.spread_deg/2*rad);
 const p=d*Math.cos(delta),r=Math.max(a,Math.min(b,p));
 return Math.hypot(d*Math.sin(delta),p-r)<=obj.radius_mm+1e-8;
}
