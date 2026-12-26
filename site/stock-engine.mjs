// Reading and checking of the territorial series written by engine/territorial_stock.py.
export const SCHEMA='deltax.territorial-stock/1';
const COUNTRY={SV:'SLV',PE:'PER',DO:'DOM',PA:'PAN'};
export const country=code=>COUNTRY[code]??code;
const number=v=>typeof v==='number'&&Number.isFinite(v);

export function parse(d){
  if(d?.schema!==SCHEMA||!d.territory?.id||!Array.isArray(d.months)||!d.months.length)throw Error('Serie territorial no reconocida');
  let previous='';
  for(const m of d.months){
    if(!/^\d{4}-\d{2}$/.test(m.month)||m.month<=previous)throw Error('Meses desordenados o repetidos');
    previous=m.month;
    if(!['calculated','no_data','processing_error'].includes(m.status))throw Error('Estado no reconocido');
    if(m.status==='calculated'&&![m.biomass_t,m.co2_t,m.area_valid_ha].every(number))throw Error('Dato no numérico');
    // A month without data never carries a value.
    if(m.status!=='calculated'&&(m.biomass_t!==null||m.co2_t!==null))throw Error('Mes sin datos con valores');
  }
  return d;
}

export function summary(d){
  const rows=d.months.filter(m=>m.status==='calculated'),changes=rows.filter(m=>number(m.delta_co2_t_ha)),by=(a,b)=>a.delta_co2_t_ha-b.delta_co2_t_ha;
  if(!rows.length)return null;
  const cover=rows.map(m=>m.coverage_pct);
  // The estimate follows the seasonal greenness, so years are compared through the same month.
  const last=rows.filter(m=>!m.partial&&number(m.co2_t_ha)).at(-1),before=last&&rows.find(m=>m.month===`${last.month.slice(0,4)-1}${last.month.slice(4)}`);
  return {sameMonth:before&&number(before.co2_t_ha)?[before,last]:null,latest:rows.at(-1),calculated:rows.length,total:d.months.length,minCoverage:Math.min(...cover),maxCoverage:Math.max(...cover),
    largestDrop:changes.filter(m=>m.delta_co2_t_ha<0).sort(by)[0]??null,largestRise:changes.filter(m=>m.delta_co2_t_ha>0).sort(by).at(-1)??null};
}

// Mean of the last twelve complete months and of the same months one year before: annual() in engine/territorial_stock.py.
export function annual(d){
  const ready=new Map(d.months.filter(m=>m.status==='calculated'&&!m.partial).map(m=>[m.month,m])),last=[...ready.keys()].at(-1);
  if(!last)return null;
  const window=Array.from({length:12},(_,i)=>new Date(Date.UTC(+last.slice(0,4),+last.slice(5)-1-i,1)).toISOString().slice(0,7)),before=m=>`${m.slice(0,4)-1}${m.slice(4)}`;
  const shared=window.filter(m=>ready.has(m)&&ready.has(before(m)));
  if(shared.length<6)return null;
  const mean=(names,k)=>names.reduce((s,m)=>s+ready.get(m)[k],0)/names.length;
  return {first_month:window.at(-1),last_month:last,months:shared.length,biomass_t_ha:mean(shared,'biomass_t_ha'),co2_t_ha:mean(shared,'co2_t_ha'),previous_co2_t_ha:mean(shared.map(before),'co2_t_ha')};
}

// The series is current only while the master keeps the geometry it was calculated with.
export async function masterState(d,rows,geometries,digest){
  const id=d.territory.id,row=rows.find(r=>r.id===id);
  if(!row)return 'retired';
  const site=geometries.additional_sites?.[id],sha=site?await digest(canonical(site.geometry)):geometries.cooperatives?.[id]?.sha256;
  if(!sha)return 'unknown';
  if(!site&&geometries.cooperatives[id].target_ha!==row.reported_area_ha)return 'outdated';
  return sha===d.territory.geometry_sha256?'current':'outdated';
}

// Same text as json.dumps(sort_keys=True, separators=(',',':')) for GeoJSON coordinates.
export function canonical(v){
  if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
  if(v&&typeof v==='object')return '{'+Object.keys(v).sort().map(k=>JSON.stringify(k)+':'+canonical(v[k])).join(',')+'}';
  return JSON.stringify(v);
}

export function csv(d){
  const fields=['month','partial','status','area_ha','area_valid_ha','coverage_pct','ndvi_mean','biomass_t','biomass_t_ha','co2_t','co2_t_ha','area_common_ha','delta_biomass_t','delta_co2_t','delta_co2_t_ha','first_scene_utc','last_scene_utc'];
  return ['territory',...fields].join(',')+'\n'+d.months.map(m=>[d.territory.id,...fields.map(f=>m[f]??'')].join(',')).join('\n')+'\n';
}

// Independent estimates that DeltaX-MRV publishes for the same geometry; a different geometry gives nothing.
export function references(d,esa,lidar,gedi){
  const same=t=>t&&t.geometry_sha256===d.territory.geometry_sha256?t:null,map=same(esa?.territories?.[d.territory.id]),flight=same(lidar?.territories?.[d.territory.id]),laser=same(gedi?.territories?.[d.territory.id]);
  const year=map?.years.filter(y=>y.status==='calculated').at(-1),months=year?d.months.filter(m=>m.status==='calculated'&&m.month.startsWith(year.year+'-')):[];
  return {esa:year?{year:year.year,value:year.biomass_t_ha,sd:year.biomass_sd_t_ha,model:months.length?months.reduce((s,m)=>s+m.biomass_t_ha,0)/months.length:null}:null,
    lidar:flight?{date:flight.heights.acquisition,value:flight.lidar.biomass_t_ha,error:flight.lidar.plot_rmse_t_ha,ha:flight.lidar.measured_ha}:null,
    gedi:laser?.status==='measured'?{value:laser.biomass_t_ha,median:laser.median_t_ha,sd:laser.sd_t_ha,footprints:laser.footprints_count,passes:laser.passes,first:laser.first_date,last:laser.last_date}:null};
}
