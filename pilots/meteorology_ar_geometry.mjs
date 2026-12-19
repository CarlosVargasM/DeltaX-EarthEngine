// Reused verbatim from CarlosVargasM/DeltaX-Meteorology meteorology.mjs, Git blob a95d332e8fc0cac6b77d9d8db04e1eb979012896.
export const countries = ['PA','SV','PE','DO'];
export function distanceKm(a,b){
 const valid=p=>p&&Number.isFinite(p.lat)&&Number.isFinite(p.lon)&&Math.abs(p.lat)<=90&&Math.abs(p.lon)<=180;
 if(!valid(a)||!valid(b)) throw new Error('Coordenadas inválidas');
 const rad=x=>x*Math.PI/180;
 const h=Math.sin(rad(b.lat-a.lat)/2)**2+Math.cos(rad(a.lat))*Math.cos(rad(b.lat))*Math.sin(rad(b.lon-a.lon)/2)**2;
 return 6371.0088*2*Math.asin(Math.sqrt(Math.min(1,Math.max(0,h))));
}
export function validObservation(o){
 return o&&countries.includes(o.country)&&typeof o.site==='string'&&typeof o.source==='string'&&o.source.trim()&&typeof o.time==='string'&&Number.isFinite(Date.parse(o.time))&&['station','radar','lightning','forecast','satellite'].includes(o.kind)&&Number.isFinite(o.lat)&&Math.abs(o.lat)<=90&&Number.isFinite(o.lon)&&Math.abs(o.lon)<=180;
}

// Distance to published observations, never inferred from missing records.
export function nearbyObservations(observer, observations){return observations.filter(validObservation).filter(o=>o.kind==='lightning'||o.kind==='radar').map(o=>({...o,distanceKm:distanceKm(observer,o)})).sort((a,b)=>a.distanceKm-b.distanceKm)}

export function bearingDeg(a,b){distanceKm(a,b);const rad=Math.PI/180;const d=(b.lon-a.lon)*rad;const y=Math.sin(d)*Math.cos(b.lat*rad);const x=Math.cos(a.lat*rad)*Math.sin(b.lat*rad)-Math.sin(a.lat*rad)*Math.cos(b.lat*rad)*Math.cos(d);return (Math.atan2(y,x)/rad+360)%360}
export function relativeBearing(bearing,heading){return ((bearing-heading+540)%360)-180}

// Local east/north/up vector, using WGS84 ECEF. Both heights must be ellipsoidal metres.
export function spatialVector(observer,target){distanceKm(observer,target);if(!Number.isFinite(observer.altitude)||!Number.isFinite(target.altitude)||observer.altitudeDatum!=='WGS84'||target.altitudeDatum!=='WGS84')return null;const rad=Math.PI/180,a=6378137,e2=0.00669437999014;function xyz(p){const lat=p.lat*rad,lon=p.lon*rad,n=a/Math.sqrt(1-e2*Math.sin(lat)**2);return [(n+p.altitude)*Math.cos(lat)*Math.cos(lon),(n+p.altitude)*Math.cos(lat)*Math.sin(lon),(n*(1-e2)+p.altitude)*Math.sin(lat)]}const x=xyz(observer),y=xyz(target),[dx,dy,dz]=y.map((v,i)=>v-x[i]),p=observer.lat*rad,l=observer.lon*rad;return {east:-Math.sin(l)*dx+Math.cos(l)*dy,north:-Math.sin(p)*Math.cos(l)*dx-Math.sin(p)*Math.sin(l)*dy+Math.cos(p)*dz,up:Math.cos(p)*Math.cos(l)*dx+Math.cos(p)*Math.sin(l)*dy+Math.sin(p)*dz}}
export function spatialAngles(v){if(!v||!Object.values(v).every(Number.isFinite)||Math.hypot(v.east,v.north,v.up)===0)return null;return {azimuth:(Math.atan2(v.east,v.north)*180/Math.PI+360)%360,elevation:Math.atan2(v.up,Math.hypot(v.east,v.north))*180/Math.PI,rangeM:Math.hypot(v.east,v.north,v.up)}}

// DeviceOrientation intrinsic Z-X'-Y'' rotation; rear camera looks along device -Z.
// Projection requires calibrated intrinsics in pixels for the actual video frame.
export function projectCamera(v,pose,k){if(!v||!pose||!k||pose.absolute!==true||![v.east,v.north,v.up,pose.alpha,pose.beta,pose.gamma,k.fx,k.fy,k.cx,k.cy,k.width,k.height].every(Number.isFinite)||k.fx<=0||k.fy<=0||k.width<=0||k.height<=0)return null;const r=Math.PI/180,a=pose.alpha*r,b=pose.beta*r,g=pose.gamma*r;const ca=Math.cos(a),sa=Math.sin(a),cb=Math.cos(b),sb=Math.sin(b),cg=Math.cos(g),sg=Math.sin(g);const x=(ca*cg-sa*sb*sg)*v.east+(sa*cg+ca*sb*sg)*v.north-cb*sg*v.up;const y=-sa*cb*v.east+ca*cb*v.north+sb*v.up;const z=-((ca*sg+sa*sb*cg)*v.east+(sa*sg-ca*sb*cg)*v.north+cb*cg*v.up);if(z<=0)return null;const u=k.cx+k.fx*x/z,w=k.cy-k.fy*y/z;return {x:u,y:w,depth:z,visible:u>=0&&u<k.width&&w>=0&&w<k.height}}
