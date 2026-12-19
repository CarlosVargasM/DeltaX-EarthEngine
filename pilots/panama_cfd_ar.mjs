
/** DeltaX Territory3D adapter: existing Meteorology geodesic/heading engine
 * + archived CFD cell state. Camera mode is directional, not optical tracking. */
export function cfdObserverDistances(D,observer){
 const N=D.nx*D.ny, distances=new Float64Array(N), bearings=new Float64Array(N);
 distances.fill(Infinity);
 for(let i=0;i<N;i++){
   if(!D.inside[i])continue;
   const cell={lat:D.geo.lat[i],lon:D.geo.lon[i]};
   distances[i]=distanceKm(observer,cell);
   bearings[i]=bearingDeg(observer,cell);
 }
 return {distances,bearings};
}
export function cfdSampleDirectional(D,pair,geo){
 const N=D.nx*D.ny,M=N*D.nz;
 const value=(key,i)=>pair[0][key][i]+(pair[1][key][i]-pair[0][key][i])*pair[2];
 let near=-1,rain=-1,water=-1;
 function pick(old,i){return old<0||geo.distances[i]<geo.distances[old]?i:old}
 for(let i=0;i<N;i++){
   if(!D.inside[i]||!Number.isFinite(geo.distances[i]))continue;
   near=pick(near,i);
   if(value('precip',i)>0)rain=pick(rain,i);
   if(value('depth',i)>0)water=pick(water,i);
 }
 if(near<0)return null;
 function point(i){return {index:i,km:geo.distances[i],bearing:geo.bearings[i],lat:D.geo.lat[i],lon:D.geo.lon[i]}}
 let k=0;while(k<D.nz&&!D.mask[k*N+near])k++;
 let wind=null;
 if(k<D.nz){
   const i=k*N+near,u=value('wind',i),v=value('wind',M+i),w=value('wind',2*M+i);
   wind={...point(near),speed:Math.hypot(u,v,w),u,v,w,zAGL:(k+.5)*D.dz-D.bed[near]};
 }
 const wet=water<0?null:{...point(water),depth:value('depth',water),speed:Math.hypot(value('water',water),value('water',N+water))};
 return {nearest:{...point(near),modelElevation:D.bed[near]+D.geo.elevationOffsetM},rain:rain<0?null:{...point(rain),mmh:value('precip',rain)},water:wet,wind};
}
if(typeof document!=='undefined'){
 const button=document.getElementById('cfd-ar-open');
 if(button){
  let lang='es',stream=null,observer=null,heading=null,geo=null,timer=null,watch=null,opening=false,active=false,generation=0;
  const tr=(es,en)=>lang==='es'?es:en;
  const fmt=(n,d=2)=>Number.isFinite(n)?n.toLocaleString(lang,{maximumFractionDigits:d}):'—';
  const overlay=document.createElement('section');overlay.hidden=true;overlay.id='cfd-ar';
  overlay.innerHTML='<video playsinline muted id="cfd-ar-video"></video><div id="cfd-ar-bar"><strong id="cfd-ar-title"></strong><button id="cfd-ar-toggle" type="button"></button><button id="cfd-ar-lang" type="button">EN</button><button id="cfd-ar-close" type="button">×</button></div><div id="cfd-ar-info"></div><div id="cfd-ar-compass"></div><div id="cfd-ar-note"></div>';
  document.body.append(overlay);
  const $ar=id=>document.getElementById(id),video=$ar('cfd-ar-video');
  const style=document.createElement('style');
  style.textContent='#cfd-ar[hidden]{display:none!important}#cfd-ar{position:fixed;inset:0;z-index:1000;background:#08121a;color:#edf5fa;font:13px system-ui}#cfd-ar-video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}#cfd-ar-bar,#cfd-ar-info,#cfd-ar-compass,#cfd-ar-note{position:absolute;left:10px;right:10px;background:#08121ae8;border:1px solid #446575;border-radius:6px;padding:10px}#cfd-ar-bar{top:10px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}#cfd-ar-title{flex:1;color:#ffb451}#cfd-ar-info{top:74px;line-height:1.55;max-width:460px}#cfd-ar-compass{bottom:78px;height:88px;overflow:hidden}#cfd-ar-note{bottom:10px;font-size:11px;line-height:1.35;color:#b6d3dd}#cfd-ar-compass .axis{position:absolute;left:12px;right:12px;top:46px;height:2px;background:#a4b9c7}#cfd-ar-compass .marker{position:absolute;top:24px;transform:translateX(-50%);color:#ffb451;font:700 13px monospace;text-shadow:0 1px 3px #000}#cfd-ar-compass .marker.water{top:52px;color:#63dce0}#cfd-ar-compass .centre{position:absolute;left:50%;top:34px;height:26px;border-left:2px solid #fff}#cfd-ar-compass .edge{position:absolute;top:4px;font-size:11px;color:#a4b9c7}';
  document.head.append(style);
  let permissionState='',cameraState='';
  function orient(e){
    // The absolute event itself identifies an absolute compass sample; some
    // user agents do not populate the redundant "absolute" flag.
    const h=Number.isFinite(e.webkitCompassHeading)?e.webkitCompassHeading:(e.type==='deviceorientationabsolute'||e.absolute===true)&&Number.isFinite(e.alpha)?(360-e.alpha)%360:null;
    if(h===null||!active)return;
    heading=(h%360+360)%360;
    const headingLine=$ar('cfd-ar-heading');
    if(headingLine)headingLine.lastChild.textContent=fmt(heading,1)+'°';
    overlay.dataset.heading=String(heading);
    // The periodic field renderer updates the directional markers without
    // re-scanning the CFD grid for every high-frequency sensor event.
  }
  async function enableOrientation(){
    const orientation=window.DeviceOrientationEvent;
    const request=generation;
    try{
      if(typeof orientation?.requestPermission==='function'&&await orientation.requestPermission()!=='granted')throw Error('denied');
      if(!active||generation!==request)return;
      window.addEventListener('deviceorientationabsolute',orient);window.addEventListener('deviceorientation',orient);
      overlay.dataset.orientationListener='installed';
    }catch(e){permissionState=tr('Permiso de brújula no disponible','Compass permission unavailable');overlay.dataset.orientationListener='denied'}
  }
  function line(label,value){
    const div=document.createElement('div');const b=document.createElement('b');b.textContent=label+' · ';div.append(b,document.createTextNode(value));return div
  }
  function direction(p){return p?fmt(p.km,3)+' km · '+fmt(p.bearing,1)+'°'+(heading===null?'':(' · '+fmt(relativeBearing(p.bearing,heading),1)+'° '+tr('rel.','rel.'))):'—'}
  function compass(sample){
    const box=$ar('cfd-ar-compass');box.replaceChildren();
    const axis=document.createElement('div');axis.className='axis';box.append(axis);
    const center=document.createElement('div');center.className='centre';box.append(center);
    for(const [pos,label] of [[2,'−180°'],[50,tr('RUMBO','HEADING')],[98,'+180°']]){
      const span=document.createElement('span');span.className='edge';span.textContent=label;span.style.left=pos+'%';span.style.transform='translateX(-50%)';box.append(span)
    }
    if(heading===null||!sample)return;
    for(const [target,cls,label] of [[sample.rain,'rain',tr('LLUVIA','RAIN')],[sample.water,'water',tr('AGUA','WATER')]]){
      if(!target)continue;
      const mark=document.createElement('div');mark.className='marker '+cls;
      mark.style.left=(50+relativeBearing(target.bearing,heading)/360*92)+'%';
      mark.textContent=label;box.append(mark)
    }
  }
  function render(){
    if(!active)return;
    const snap=window.cfdReplaySnapshot,info=$ar('cfd-ar-info');
    $ar('cfd-ar-title').textContent='DELTAX / '+tr('RA CFD','CFD AR');
    $ar('cfd-ar-lang').textContent=lang==='es'?'EN':'ES';
    $ar('cfd-ar-toggle').textContent=window.cfdState?.().playing?tr('Pausar','Pause'):tr('Reproducir','Play');
    $ar('cfd-ar-note').textContent=tr('Escenario CFD histórico, no observación en vivo. Brújula 360°: guía direccional, no anclaje óptico. No se confunde el relieve ortométrico con la altitud GPS.','Historical CFD scenario, not a live observation. 360° compass: directional guide, not optical anchoring. Orthometric terrain is not equated with GPS height.');
    info.replaceChildren();
    if(!snap||!snap.data.geo){info.append(line(tr('CFD','CFD'),tr('Estado o coordenadas no disponibles','State or coordinates unavailable')));compass(null);return}
    info.append(line(snap.data.meta.name,tr('Tiempo simulado','Simulated time')+' '+fmt(snap.time,2)+' s'));
    if(cameraState)info.append(line(tr('Cámara','Camera'),cameraState));
    const headingLine=line(tr('Rumbo','Heading'),heading===null?(permissionState||tr('Esperando orientación absoluta','Waiting for absolute heading')):fmt(heading,1)+'°');headingLine.id='cfd-ar-heading';info.append(headingLine);
    if(!observer||!geo){info.append(line('GPS',tr('Esperando ubicación autorizada','Waiting for permitted location')));compass(null);return}
    const sample=cfdSampleDirectional(snap.data,snap.frame,geo);
    if(!sample){info.append(line(tr('Territorio','Territory'),tr('Sin celdas válidas','No valid cells')));compass(null);return}
    info.append(line(tr('Celda más próxima','Nearest cell'),direction(sample.nearest)+' · '+fmt(sample.nearest.modelElevation)+' m '+tr('elevación del modelo','model elevation')));
    info.append(line(tr('Viento CFD','CFD wind'),sample.wind?fmt(sample.wind.speed)+' m/s · '+fmt(sample.wind.zAGL)+' m AGL · '+direction(sample.wind):'—'));
    info.append(line(tr('Lluvia CFD','CFD rain'),sample.rain?fmt(sample.rain.mmh,3)+' mm/h · '+direction(sample.rain):tr('Sin precipitación positiva en el estado','No positive precipitation in this state')));
    info.append(line(tr('Agua CFD','CFD water'),sample.water?fmt(sample.water.depth,6)+' m · '+fmt(sample.water.speed,4)+' m/s · '+direction(sample.water):tr('Sin profundidad positiva en el estado','No positive depth in this state')));
    compass(sample);
  }
  function stop(){
    generation++;active=false;overlay.hidden=true;opening=false;delete overlay.dataset.heading;delete overlay.dataset.orientationListener;
    stream?.getTracks().forEach(t=>t.stop());stream=null;video.srcObject=null;delete overlay.dataset.cameraStatus;
    if(watch!==null&&navigator.geolocation)navigator.geolocation.clearWatch(watch);watch=null;
    window.removeEventListener('deviceorientationabsolute',orient);window.removeEventListener('deviceorientation',orient);
    if(timer!==null)clearInterval(timer);timer=null;observer=null;geo=null;heading=null;
  }
  button.onclick=async()=>{
    if(active||opening)return;
    opening=true;active=true;const request=++generation;overlay.hidden=false;cameraState='';permissionState='';render();
    enableOrientation();
    if(navigator.geolocation)watch=navigator.geolocation.watchPosition(({coords})=>{
      if(!active||request!==generation)return;
      observer={lat:coords.latitude,lon:coords.longitude,altitude:coords.altitude,altitudeDatum:'WGS84'};
      const snap=window.cfdReplaySnapshot;
      if(snap?.data.geo)geo=cfdObserverDistances(snap.data,observer);
      render();
    },()=>{if(request===generation){observer=null;geo=null;render()}},{enableHighAccuracy:true});
    timer=setInterval(()=>{if(observer&&!geo&&window.cfdReplaySnapshot?.data.geo)geo=cfdObserverDistances(window.cfdReplaySnapshot.data,observer);render()},350);
    try{
      const incoming=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'}},audio:false});
      if(!active||request!==generation){incoming.getTracks().forEach(t=>t.stop());return}
      stream=incoming;video.srcObject=stream;overlay.dataset.cameraStatus='stream';await video.play();
    }catch(e){if(request===generation){cameraState=tr('No disponible o permiso denegado; se conserva la guía','Unavailable or denied; directional guide remains');overlay.dataset.cameraStatus='unavailable';}}
    finally{if(request===generation){opening=false;render()}}
  };
  $ar('cfd-ar-close').onclick=stop;
  $ar('cfd-ar-lang').onclick=()=>{lang=lang==='es'?'en':'es';render()};
  $ar('cfd-ar-toggle').onclick=()=>{document.getElementById('play')?.click();render()};
  window.addEventListener('pagehide',stop);
 }
}
