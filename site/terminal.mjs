import {annual,canonical,country as code,csv,masterState,parse,references,summary} from './stock-engine.mjs';
const MRV='https://raw.githubusercontent.com/CarlosVargasM/DeltaX-MRV/main/',MASTER=MRV+'engine/',$=id=>document.getElementById(id);
const names={SLV:'El Salvador',PER:'Perú',DOM:'República Dominicana',PAN:'Panamá'},f=(x,n=2)=>Number.isFinite(x)?x.toLocaleString('es-CL',{maximumFractionDigits:n}):'—';
const params=new URLSearchParams(location.search),charts={};
let country=names[params.get('country')]?params.get('country'):'SLV',index=[],data=null,state='',request=0,master;
const independent={esa:null,lidar:null,gedi:null};
function el(t,s){const a=document.createElement(t);if(s!==undefined)a.textContent=s;return a}
async function json(url){const r=await fetch(url,{cache:'no-cache'});if(!r.ok)throw Error('HTTP '+r.status);return r.json()}
const digest=async text=>[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text)))].map(b=>b.toString(16).padStart(2,'0')).join('');
for(const [k,n] of Object.entries(names)){const b=el('button',n);b.dataset.c=k;b.onclick=()=>{country=k;territories()};$('countries').append(b)}
$('territories').onclick=function(){const u=new URL(this.href);u.searchParams.set('country',country);if(data)u.searchParams.set('territory',data.territory.id);this.href=u.href};
function chart(id,series,unit){if(!charts[id])return;charts[id].setOption({animation:false,textStyle:{color:'#bbcad6',fontSize:10},legend:{right:8,textStyle:{color:'#bbcad6',fontSize:9}},tooltip:{trigger:'axis'},grid:{left:58,right:15,top:32,bottom:30},xAxis:{type:'category',data:(data?.months??[]).map(r=>r.month)},yAxis:{type:'value',name:unit,scale:id==='stock',splitLine:{lineStyle:{color:'#344653'}}},series},true)}
const STATES={current:'Calculado con la geometría vigente del maestro.',outdated:'EL MAESTRO CAMBIÓ después de este cálculo: la serie corresponde a la geometría o superficie anterior y debe recalcularse.',retired:'El territorio ya no está en el maestro.',unknown:'No se pudo comprobar la geometría en el maestro.',pending:'Comprobando la geometría del maestro…'};
function render(){
  const rows=data?.months??[],s=data&&summary(data),y=data&&annual(data),r=s?.latest,t=data?.territory,ref=data&&references(data,independent.esa,independent.lidar,independent.gedi);
  $('scope').textContent=t?`${t.name} · ${names[code(t.country)]??t.country} · ${f(t.master_area_ha??rows[0]?.area_ha)} ha en ${f(t.parcel_count,0)} polígono(s) del maestro · ${s?`último mes calculado: ${r.month}${r.partial?' (parcial)':''}`:'sin meses calculados'} · `:`Sin serie territorial publicada para ${names[country]}.`;
  if(t){const m=el('span',STATES[state]);m.className=state==='outdated'||state==='retired'?'negative':'';$('scope').append(m)}
  $('tiles').replaceChildren(...[['Biomasa aérea estimada',f(r?.biomass_t)+' t'],['CO₂ almacenado estimado',f(r?.co2_t)+' t'],['CO₂ almacenado por hectárea',f(r?.co2_t_ha)+' t/ha'],['CO₂ almacenado, media anual',y?`${f(y.co2_t_ha,1)} t/ha (año anterior: ${f(y.previous_co2_t_ha,1)})`:'—'],['Biomasa según la ESA'+(ref?.esa?' ('+ref.esa.year+')':''),ref?.esa?f(ref.esa.value,1)+' ± '+f(ref.esa.sd,1)+' t/ha':'—'],['Superficie con dato válido',r?`${f(r.area_valid_ha)} ha (${f(r.coverage_pct,1)} %)`:'—']].map(([n,v])=>{const d=el('div',n);d.append(el('strong',v));return d}));
  chart('stock',[['Biomasa','biomass_t_ha'],['CO₂ almacenado','co2_t_ha']].map(([name,k])=>({name,type:'line',connectNulls:false,data:rows.map(m=>m[k])})),'t/ha');
  chart('delta',[{name:'Variación de CO₂ almacenado',type:'bar',data:rows.map(m=>({value:m.delta_co2_t_ha,itemStyle:{color:m.delta_co2_t_ha<0?'#ed967c':'#71cbb1'}}))}],'t/ha');
  chart('coverage',[['Válida','area_valid_ha'],['Común con el mes anterior','area_common_ha']].map(([name,k])=>({name,type:'bar',data:rows.map(m=>m[k])})),'ha');
  $('focus').textContent=s?`${s.calculated} de ${s.total} meses calculados · cobertura ${f(s.minCoverage,1)}–${f(s.maxCoverage,1)} %. Las toneladas de meses con distinta superficie válida no se restan entre sí: la variación usa solo la superficie común. No es un flujo de CO₂ ni un crédito. Dentro de cada año la estimación sigue el verdor estacional, no el carbono de la madera: use la media anual o compare el mismo mes entre años${s.sameMonth?` (${s.sameMonth.map(m=>`${m.month}: ${f(m.co2_t_ha)} t/ha`).join('; ')})`:''}.${y?` La media anual va de ${y.first_month} a ${y.last_month} y usa los ${y.months} meses calculados en ambos años; un descenso puede deberse a un año más seco y no prueba pérdida de árboles.`:''}`:'';
  if(ref?.esa&&Number.isFinite(ref.esa.model))$('focus').prepend(el('p',`Contraste de ${ref.esa.year}: media del modelo ${f(ref.esa.model,1)} t/ha; mapa de la ESA ${f(ref.esa.value,1)} ± ${f(ref.esa.sd,1)} t/ha.${ref.lidar?` LiDAR del ${ref.lidar.date}: ${f(ref.lidar.value,1)} ± ${f(ref.lidar.error,1)} t/ha en ${f(ref.lidar.ha,1)} ha.`:''}${ref.gedi?` Láser GEDI de la NASA (${ref.gedi.first.slice(0,4)}–${ref.gedi.last.slice(0,4)}): mediana ${f(ref.gedi.median,1)} y media ${f(ref.gedi.value,1)} t/ha; puntos medidos: ${f(ref.gedi.footprints,0)}, pasadas: ${f(ref.gedi.passes,0)}.`:''} Frente a otras fuentes, el modelo por NDVI suele dar más en cultivos y menos en bosque.`));
  $('rows').replaceChildren(...rows.slice().reverse().map(m=>{const tr=el('tr'),missing={no_data:'sin dato válido',processing_error:'error de lectura'}[m.status];
    [m.month+(m.partial?'*':''),m.last_scene_utc?.slice(0,10)??missing??'—',f(m.area_valid_ha),f(m.ndvi_mean,3),f(m.biomass_t),f(m.co2_t),f(m.co2_t_ha),f(m.delta_co2_t_ha),f(m.area_common_ha)].forEach((v,i)=>{const td=el('td',v);if(i===7&&Number.isFinite(m.delta_co2_t_ha))td.className=m.delta_co2_t_ha<0?'negative':m.delta_co2_t_ha>0?'positive':'';tr.append(td)});return tr}));
  $('csv').hidden=$('json').hidden=!data;if(t)$('json').href='territorial-stock/'+t.id+'.json';
}
async function select(id){
  const mine=++request;$('status').textContent='';data=null;
  if(!id){render();return}
  try{
    const d=parse(await json('territorial-stock/'+encodeURIComponent(id)+'.json'));if(mine!==request)return;
    data=d;state='pending';render();
    try{const [rows,geometries]=await (master??=Promise.all([json(MASTER+'DeltaX-Master-Cooperatives.json'),json(MASTER+'DeltaX-Master-Geometries.json')]));const found=await masterState(d,rows,geometries,digest);if(mine!==request)return;state=found}
    catch{master=undefined;if(mine!==request)return;state='unknown'}
    render();
  }catch(e){if(mine===request){$('status').textContent='No se pudo leer la serie: '+e.message;render()}}
}
function territories(wanted){
  document.querySelectorAll('[data-c]').forEach(b=>b.classList.toggle('active',b.dataset.c===country));
  const own=index.filter(t=>code(t.country)===country);
  $('territory').replaceChildren(...own.map(t=>new Option(t.name,t.id)));$('territory').disabled=!own.length;
  const id=own.find(t=>t.id===wanted)?.id??own[0]?.id;if(id)$('territory').value=id;return select(id);
}
$('territory').onchange=()=>select($('territory').value);
$('csv').onclick=()=>{const a=el('a');a.href=URL.createObjectURL(new Blob([csv(data)],{type:'text/csv'}));a.download=data.territory.id+'-biomasa-co2.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)};
if(window.echarts)for(const id of ['stock','delta','coverage']){charts[id]=echarts.init($(id));new ResizeObserver(()=>charts[id].resize()).observe($(id))}
render();
for(const [key,file] of [['esa','esa-biomass'],['lidar','lidar-biomass'],['gedi','gedi-biomass']])json(MRV+'data/'+file+'/territories.json').then(d=>{independent[key]=d;render()}).catch(()=>{});
try{index=await json('territorial-stock/index.json');const wanted=index.find(t=>t.id===params.get('territory'));if(wanted)country=code(wanted.country);await territories(wanted?.id)}catch(e){$('status').textContent='No se pudo leer el índice de territorios: '+e.message}
