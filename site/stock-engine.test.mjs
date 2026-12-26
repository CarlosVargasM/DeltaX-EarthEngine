import test from 'node:test';import assert from 'node:assert/strict';import {createHash} from 'node:crypto';import {readFile,readdir} from 'node:fs/promises';
import {annual,canonical,csv,masterState,parse,references,summary} from './stock-engine.mjs';
const folder=new URL('./territorial-stock/',import.meta.url),read=async n=>JSON.parse(await readFile(new URL(n,folder),'utf8'));
const digest=async t=>createHash('sha256').update(t).digest('hex');
const month=(m,x={})=>({month:m,partial:false,status:'calculated',biomass_t:10,co2_t:17,area_valid_ha:1,coverage_pct:90,delta_co2_t_ha:null,...x});
const series=months=>({schema:'deltax.territorial-stock/1',territory:{id:'T-1',geometry_sha256:'a'},months});

test('published series are valid and the index matches its files',async()=>{
  const index=await read('index.json'),files=(await readdir(folder)).filter(f=>f!=='index.json').sort();
  assert.deepEqual(index.map(t=>t.file).sort(),files);assert.ok(index.length);
  for(const entry of index){const d=parse(await read(entry.file));assert.equal(d.territory.id,entry.id);assert.equal(d.territory.geometry_sha256,entry.geometry_sha256);
    for(const m of d.months.filter(m=>m.status==='calculated')){assert.ok(m.area_valid_ha<=m.area_ha+1e-6);assert.ok(Math.abs(m.co2_t-m.biomass_t*.47*44/12)<=.01);assert.ok(m.area_common_ha===null||m.area_common_ha<=m.area_valid_ha+1e-3)}}
});
test('missing months stay without a value and bad series are rejected',()=>{
  parse(series([month('2026-01'),month('2026-02',{status:'no_data',biomass_t:null,co2_t:null})]));
  assert.throws(()=>parse(series([month('2026-01',{status:'no_data'})])));
  assert.throws(()=>parse(series([month('2026-02'),month('2026-01')])));
  assert.throws(()=>parse({...series([month('2026-01')]),schema:'other'}));
});
test('summary keeps the sign of the changes',()=>{
  const s=summary(series([month('2026-01'),month('2026-02',{delta_co2_t_ha:-2}),month('2026-03',{delta_co2_t_ha:3})]));
  assert.equal(s.largestDrop.month,'2026-02');assert.equal(s.largestRise.month,'2026-03');assert.equal(s.latest.month,'2026-03');
  assert.equal(summary(series([month('2026-01',{status:'no_data'})])),null);
});
test('a change in the master marks the series as outdated',async()=>{
  const d=series([month('2026-01')]),rows=[{id:'T-1',reported_area_ha:5}],g=sha=>({cooperatives:{'T-1':{sha256:sha,target_ha:5}}});
  assert.equal(await masterState(d,rows,g('a'),digest),'current');assert.equal(await masterState(d,rows,g('b'),digest),'outdated');
  assert.equal(await masterState(d,[{id:'T-1',reported_area_ha:6}],g('a'),digest),'outdated');assert.equal(await masterState(d,[],g('a'),digest),'retired');
  const geometry={type:'Polygon',coordinates:[[[-79.5,8.9],[1,2]]]};
  assert.equal(canonical(geometry),'{"coordinates":[[[-79.5,8.9],[1,2]]],"type":"Polygon"}');
  assert.equal(await masterState({...d,territory:{id:'T-1',geometry_sha256:await digest(canonical(geometry))}},rows,{additional_sites:{'T-1':{geometry}}},digest),'current');
});
test('independent estimates need the same geometry',()=>{
  const d=series([month('2026-01')]),esa=sha=>({territories:{'T-1':{geometry_sha256:sha,years:[{year:2023,status:'calculated',biomass_t_ha:1,biomass_sd_t_ha:1},{year:2024,status:'calculated',biomass_t_ha:7,biomass_sd_t_ha:5},{year:2025,status:'no_data'}]}}});
  assert.deepEqual(references(d,esa('a')).esa,{year:2024,value:7,sd:5,model:null});assert.equal(references(d,esa('b')).esa,null);
  const y=series([month('2024-01'),month('2024-02'),month('2025-01')]);y.months[1].biomass_t_ha=y.months[0].biomass_t_ha+2;assert.equal(references(y,esa('a')).esa.model,y.months[0].biomass_t_ha+1);assert.deepEqual(references(d),{esa:null,lidar:null,gedi:null});
  const gedi=(sha,status='measured')=>({territories:{'T-1':{geometry_sha256:sha,status,biomass_t_ha:80,median_t_ha:60,sd_t_ha:30,footprints_count:12,passes:3,first_date:'2019-05-01',last_date:'2023-02-01'}}});
  assert.equal(references(d,null,null,gedi('a')).gedi.footprints,12);assert.equal(references(d,null,null,gedi('a')).gedi.median,60);assert.equal(references(d,null,null,gedi('b')).gedi,null);assert.equal(references(d,null,null,gedi('a','no_footprints')).gedi,null);
});
test('the annual mean uses only the months calculated in both years',async()=>{
  const m=(month,co2_t_ha,x={})=>({month,partial:false,status:'calculated',biomass_t:1,co2_t:1,area_valid_ha:1,coverage_pct:90,biomass_t_ha:co2_t_ha/2,co2_t_ha,...x}),two=['01','02','03','04','05','06'];
  const d=series([...two.map(n=>m('2025-'+n,10)),m('2025-07',90),...two.map(n=>m('2026-'+n,20)),m('2026-07',null,{status:'no_data',biomass_t:null,co2_t:null}),m('2026-08',99,{partial:true})]);
  assert.deepEqual(annual(d),{first_month:'2025-07',last_month:'2026-06',months:6,biomass_t_ha:10,co2_t_ha:20,previous_co2_t_ha:10});
  assert.equal(annual(series([m('2026-01',5)])),null);
  for(const entry of await read('index.json')){const a=annual(parse(await read(entry.file)));
    if(!a){assert.equal(entry.annual,null);continue}
    for(const k of ['first_month','last_month','months'])assert.equal(entry.annual[k],a[k]);
    for(const k of ['biomass_t_ha','co2_t_ha','previous_co2_t_ha'])assert.ok(Math.abs(entry.annual[k]-a[k])<1e-3)}
});
test('CSV export',()=>assert.equal(csv(series([month('2026-01')])).split('\n').length,3));
test('years are compared through the same complete month',()=>{
  const m=(month,co2_t_ha,partial=false)=>({month,partial,status:'calculated',biomass_t:1,co2_t:1,area_valid_ha:1,coverage_pct:90,co2_t_ha});
  assert.deepEqual(summary(series([m('2025-11',50),m('2026-04',9),m('2026-11',60),m('2026-12',30,true)])).sameMonth.map(x=>x.co2_t_ha),[50,60]);
  assert.equal(summary(series([m('2026-10',50),m('2026-11',60)])).sameMonth,null);
});
