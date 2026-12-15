// Georeferenced native DEM, 1:1 vertical scale, WorldCover at original sample centres.
const T=D.native,V=T.vertices,F=T.faces,S=T.summary;
let nativeCenterX=0,nativeCenterY=0,terrainKey="",terrainCanvas=document.createElement("canvas");
const groups=Array.from({length:F.length},()=>[]);
T.cover_faces.forEach((f,i)=>groups[f].push(T.cover[i]));
const low=V.reduce((a,b)=>a[2]<b[2]?a:b),high=V.reduce((a,b)=>a[2]>b[2]?a:b);
const palette={10:[31,87,44],20:[102,124,67],30:[123,149,75],40:[151,145,81],50:[152,146,136],60:[162,141,111],70:[219,229,232],80:[31,92,127],90:[65,124,113],95:[27,91,65],100:[138,153,90]};
const binSize=Math.max(15,S.dem_native_spacing_m*2),bins=new Map();
F.forEach((f,i)=>{let v=f.map(k=>V[k]),xs=v.map(a=>a[0]),ys=v.map(a=>a[1]);for(let x=Math.floor(Math.min(...xs)/binSize);x<=Math.floor(Math.max(...xs)/binSize);x++)for(let y=Math.floor(Math.min(...ys)/binSize);y<=Math.floor(Math.max(...ys)/binSize);y++){let k=x+","+y;if(!bins.has(k))bins.set(k,[]);bins.get(k).push(i)}});
function nativeHeight(x,y){for(const i of bins.get(Math.floor(x/binSize)+","+Math.floor(y/binSize))||[]){const [a,b,c]=F[i].map(k=>V[k]);const den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);if(!den)continue;const u=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/den,v=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/den;if(u>=-1e-6&&v>=-1e-6&&u+v<=1+1e-6)return u*a[2]+v*b[2]+(1-u-v)*c[2]}return null}
function initNative(){
 $("relief").textContent="DEM: "+S.dem_min_m.toFixed(1)+"–"+S.dem_max_m.toFixed(1)+" m s. n. m. · desnivel "+S.relief_m.toFixed(1)+" m · escala 1:1";
 $("error").textContent=S.worldcover_not_draped?"Cobertura sin DEM: "+S.worldcover_not_draped+" muestras conservadas":"Cobertura georreferenciada";
 $("fullscreen").onclick=()=>{if(document.fullscreenElement)document.exitFullscreen();else document.documentElement.requestFullscreen().catch(e=>$("error").textContent=e.message)};
}
function fitNative(){
 // Fit camera-projected terrain bounds, not the coarse CFD domain's longest side.
 let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
 for(const p of V){let x=p[0]-Lx/2,y=p[1]-Ly/2,a=x*Math.cos(yaw)-y*Math.sin(yaw),b=x*Math.sin(yaw)+y*Math.cos(yaw),h=b*Math.sin(pitch)-p[2]*Math.cos(pitch);minX=Math.min(minX,a);maxX=Math.max(maxX,a);minY=Math.min(minY,h);maxY=Math.max(maxY,h)}
 const margins=W<680?{left:18,right:18,top:185,bottom:110}:{left:190,right:175,top:100,bottom:95};
 const availableW=Math.max(W*.58,W-margins.left-margins.right),availableH=Math.max(H*.40,H-margins.top-margins.bottom);
 scale=Math.min(availableW/Math.max(maxX-minX,1),availableH/Math.max(maxY-minY,1))*zoom;
 nativeCenterX=-(maxX+minX)*scale/2+(margins.left-margins.right)/2;
 nativeCenterY=-(maxY+minY)*scale/2+(margins.top-margins.bottom)/2-H*.03;
}
function shade(cl,n){
 const sun=[-.48,-.61,.63],dot=Math.max(0,n[0]*sun[0]+n[1]*sun[1]+n[2]*sun[2]),intensity=.44+dot*.72;
 const p=$("cover").checked?(palette[cl]||[111,128,85]):[122,137,101];
 return "rgb("+p.map(v=>Math.round(Math.min(255,v*intensity))).join(",")+")"
}
function contour(g,verts){
 const z=verts.map(p=>p[2]+S.dem_min_m-low[2]),mn=Math.min(...z),mx=Math.max(...z),step=S.relief_m>60?10:S.relief_m>15?5:2;
 g.strokeStyle="rgba(235,227,185,.30)";g.lineWidth=.65;
 for(let h=Math.ceil(mn/step)*step;h<mx;h+=step){const q=[];for(let i=0;i<3;i++){let j=(i+1)%3;if((z[i]<=h&&z[j]>h)||(z[j]<=h&&z[i]>h)){let f=(h-z[i])/(z[j]-z[i]);q.push(project(...verts[i].map((a,k)=>a+(verts[j][k]-a)*f)))}}if(q.length===2){g.beginPath();g.moveTo(q[0][0],q[0][1]);g.lineTo(q[1][0],q[1][1]);g.stroke()}}
}
function terrain(f){
 const key=[W,H,yaw,pitch,zoom,panX,panY,$("cover").checked,$("contour").checked,$("edge").checked,$("historic").checked].join("|");
 if(key!==terrainKey){
 terrainKey=key;const d=Math.min(devicePixelRatio||1,2);terrainCanvas.width=Math.round(W*d);terrainCanvas.height=Math.round(H*d);const g=terrainCanvas.getContext("2d");g.setTransform(d,0,0,d,0,0);
 const projected=V.map(v=>project(...v)),ordered=F.map((face,i)=>({i,depth:face.reduce((a,k)=>a+projected[k][2],0)/3})).sort((a,b)=>a.depth-b.depth);
 for(const {i} of ordered){
   const face=F[i],v=face.map(k=>V[k]),p=face.map(k=>projected[k]),n=T.normals[i];
   g.beginPath();p.forEach((a,k)=>k?g.lineTo(a[0],a[1]):g.moveTo(a[0],a[1]));g.closePath();
   g.fillStyle=shade(T.classes[i],n);g.fill();g.strokeStyle=g.fillStyle;g.lineWidth=.65;g.stroke();
   if($("cover").checked&&groups[i].length){
     g.save();g.clip();const nx=n[0],ny=n[1],nz=n[2];
     for(const sample of groups[i]){let [x,y,z,cl]=sample,r=5.2;
       const q=[[-r,-r],[r,-r],[r,r],[-r,r]].map(([a,b])=>project(x+a,y+b,z-(nx*a+ny*b)/Math.max(nz,1e-6)));
       g.fillStyle=shade(cl,n);g.beginPath();q.forEach((a,k)=>k?g.lineTo(a[0],a[1]):g.moveTo(a[0],a[1]));g.closePath();g.fill();
     }g.restore();
   }
   if($("contour").checked)contour(g,v);
 }
 if($("historic").checked){g.fillStyle="rgba(44,151,212,.60)";for(const sample of T.cover){if(sample[3]!==80)continue;const q=project(sample[0],sample[1],sample[2]+.2);g.fillRect(q[0]-2,q[1]-2,4,4)}}
 if($("edge").checked){g.strokeStyle="#ffc875";g.lineWidth=1.4;for(const line of T.boundaries){g.beginPath();line.forEach((v,i)=>{const p=project(...v);i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])});g.stroke()}}
 // The surveyed raster's extrema, not invented hill summits.
 for(const [v,label] of [[high,S.dem_max_m.toFixed(1)+" m"],[low,S.dem_min_m.toFixed(1)+" m"]]){const p=project(...v);g.fillStyle="#fbd18b";g.beginPath();g.arc(p[0],p[1],3,0,Math.PI*2);g.fill();g.strokeStyle="#101820";g.lineWidth=3;g.font="600 12px system-ui";g.strokeText(label,p[0]+6,p[1]-8);g.fillText(label,p[0]+6,p[1]-8)}
 let meters=scale>1?100:scale>.3?200:500,bar=meters*scale,x=W-20-bar,y=H-110;g.strokeStyle="#d9e5e8";g.lineWidth=2;g.beginPath();g.moveTo(x,y-4);g.lineTo(x,y);g.lineTo(x+bar,y);g.lineTo(x+bar,y-4);g.stroke();g.font="11px monospace";g.fillStyle="#d9e5e8";g.fillText(meters+" m (horizontal)",x,y-8);
 }
 ctx.drawImage(terrainCanvas,0,0,W,H);
}
