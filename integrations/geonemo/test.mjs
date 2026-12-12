import {createGeoNeMoAdapter} from './adapter.mjs';
async function runTests(create) {
  let passed=0;
  const assert=(value,msg)=>{if(!value)throw new Error(msg);passed++;};
  const calls=[];
  const fixture={
    catalog_list_collections:()=>({items:[{name:"fixture"}]}),
    catalog_search:()=>({items:[{id:"scene-1"}]}),
    catalog_get_record:()=>({id:"scene-1"}),
    retrieval_list_corpora:()=>({items:[{id:"fixture"}]}),
    retrieval_list_artifacts:(a)=>a.after?{items:[{artifact_id:"q",space_id:"s",locator:{sensing_time:"2026-01-01"}}]}:{items:[],next_after:"p2"},
    retrieval_contracts:()=>({profiles:[{id:"profile",spaces:["s"]}]}),
    retrieval_search:()=>({partial:false,items:[{matches:[{artifact_id:"q",score:0},{artifact_id:"m",score:-0.1,locator:{center_lat:13.5,center_lon:-88.9}},{artifact_id:"m",score:-0.1}]}]}),
    gkb_get_artifact:()=>({artifact_id:"g"})
  };
  const session={async callTool({name,arguments:a}){calls.push({name,a});return {structuredContent:fixture[name](a)};}};
  const adapter=await create(session);
  assert((await adapter.collections()).items.length===1,"collections");
  assert((await adapter.searchScenes({collection:"fixture",bbox:[-89,13,-88,14]})).items[0].id==="scene-1","search");
  assert((await adapter.scene({collection:"fixture",recordId:"scene-1"})).id==="scene-1","scene");
  assert((await adapter.corpora()).items.length===1,"corpora");
  const result=await adapter.similar({corpusId:"fixture",artifactId:"q"});
  assert(result.matches.length===1&&result.matches[0].artifactId==="m","exclude self and duplicates");
  assert(result.status==="candidate_only"&&result.matches[0].evidence==="retrieval://fixture/m","traceability");
  assert(calls.filter(c=>c.name==="retrieval_list_artifacts").length===2,"pagination");
  assert(calls.find(c=>c.name==="retrieval_search").a.request.queries.s.artifact_id==="q","request contract");
  assert((await adapter.readFinding("g")).artifact_id==="g","GKB read");
  const rejects=async(fn)=>{try{await fn();return false;}catch{return true;}};
  assert(await rejects(()=>adapter.searchScenes({collection:"fixture",bbox:[-88,13,-89,14]})),"invalid bbox");
  fixture.retrieval_search=()=>({partial:true,items:[]});
  assert(await rejects(()=>adapter.similar({corpusId:"fixture",artifactId:"q"})),"partial rejected");
  fixture.retrieval_contracts=()=>({profiles:[]});
  assert(await rejects(()=>adapter.similar({corpusId:"fixture",artifactId:"q"})),"incompatible profile rejected");
  fixture.retrieval_list_artifacts=()=>({items:[],next_after:"loop"});
  assert(await rejects(()=>adapter.similar({corpusId:"fixture",artifactId:"q"})),"pagination cycle");
  const bad=await create({callTool:async()=>({isError:true})});
  assert(await rejects(()=>bad.collections()),"upstream error");
  return {passed,failed:0,fixture:"synthetic MCP responses; not a live GeoNeMo instance"};
}
console.log(JSON.stringify(await runTests(createGeoNeMoAdapter),null,2));
