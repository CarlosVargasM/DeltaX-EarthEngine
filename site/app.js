'use strict';
const ROOT='https://storage.googleapis.com/earthengine-stac/catalog/catalog.json';
const $=id=>document.getElementById(id);
let all=[];
function trusted(href,base=ROOT){const u=new URL(href,base);if(u.origin!=='https://storage.googleapis.com'||!u.pathname.startsWith('/earthengine-stac/catalog/'))throw new Error('Fuente no autorizada');return u.href;}
async function load(url){const r=await fetch(trusted(url),{credentials:'omit'});if(!r.ok)throw new Error('HTTP '+r.status);return r.json();}
function options(el,rows,label){el.replaceChildren(new Option(label,''));for(const r of rows)el.add(new Option(r.title||r.id,r.url));}
function children(doc,base){return (doc.links||[]).filter(x=>x.rel==='child').map(x=>({title:x.title||x.href.split('/').pop().replace('.json',''),url:trusted(x.href,base)}));}
function table(id,rows,fields){const target=$(id);target.replaceChildren();if(!Array.isArray(rows)||!rows.length)return;const t=document.createElement('table'),head=t.createTHead().insertRow();for(const k of fields){const th=document.createElement('th');th.textContent=k;head.append(th);}const body=t.createTBody();for(const r of rows.slice(0,500)){const tr=body.insertRow();for(const k of fields){const td=tr.insertCell();td.textContent=r[k]==null?'—':typeof r[k]==='object'?JSON.stringify(r[k]):String(r[k]);}}target.append(t);}
function filter(){const s=$('search').value.toLowerCase();options($('dataset'),all.filter(x=>x.title.toLowerCase().includes(s)),'Selecciona conjunto');$('detail').hidden=true;}
async function boot(){try{const r=await load(ROOT),groups=children(r,ROOT);$('groups').textContent=groups.length+' grupos';options($('provider'),groups,'Selecciona grupo');$('catalogStatus').textContent='Catálogo oficial disponible.';}catch(e){$('catalogStatus').textContent='No se pudo acceder al catálogo. Consulta el enlace oficial o vuelve a cargar.';}}
$('provider').onchange=async()=>{all=[];filter();const url=$('provider').value;if(!url)return;try{const r=await load(url);if($('provider').value!==url)return;all=children(r,url);filter();$('catalogStatus').textContent=all.length+' conjuntos encontrados.';}catch(e){$('catalogStatus').textContent='No se pudo cargar este grupo.';}};
$('search').oninput=filter;
$('dataset').onchange=async()=>{const url=$('dataset').value;$('detail').hidden=true;if(!url)return;try{const d=await load(url);if($('dataset').value!==url)return;$('name').textContent=d.title||d.id;$('description').textContent=d.description||'';$('metadata').href=url;const bands=d.summaries?.['eo:bands']||d.properties?.['eo:bands']||[];table('bands',bands,['name','description','gsd']);$('detail').hidden=false;}catch(e){$('catalogStatus').textContent='No se pudo cargar la ficha.';}};

boot();
