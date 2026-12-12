// DeltaX shared GeoNeMo adapter. NVIDIA GeoNeMo 0.2.0 MCP contracts.
export async function createGeoNeMoAdapter(session) {
  const call = async (name,args) => {
    const result=await session.callTool({name,arguments:args});
    if(result.isError || !result.structuredContent || typeof result.structuredContent !== "object") throw new Error("GeoNeMo tool failed: "+name);
    return result.structuredContent;
  };
  const validId=(v)=>typeof v==="string" && v.trim().length>0;
  const bboxOk=(b)=>Array.isArray(b)&&b.length===4&&b.every(Number.isFinite)&&b[0]>=-180&&b[2]<=180&&b[1]>=-90&&b[3]<=90&&b[0]<b[2]&&b[1]<b[3];
  return {
    async collections(){return call("catalog_list_collections",{});},
    async searchScenes({collection,bbox,filters={},limit=50}){
      if(!validId(collection)||!bboxOk(bbox)||!Number.isInteger(limit)||limit<1||limit>100) throw new Error("Invalid scene query");
      return call("catalog_search",{collection,bbox,filters,limit});
    },
    async scene({collection,recordId}){
      if(!validId(collection)||!validId(recordId)) throw new Error("Invalid record");
      return call("catalog_get_record",{collection,record_id:recordId});
    },
    async corpora(){return call("retrieval_list_corpora",{});},
    async similar({corpusId,artifactId,limit=10}){
      if(!validId(corpusId)||!validId(artifactId)||!Number.isInteger(limit)||limit<1||limit>49) throw new Error("Invalid retrieval query");
      let after, query;
      const seen=new Set();
      do {
        const page=await call("retrieval_list_artifacts",{corpus_id:corpusId,limit:100,...(after?{after}:{})});
        query=page.items.find(x=>x.artifact_id===artifactId);
        after=page.next_after;
        if(after && seen.has(after)) throw new Error("Pagination cycle");
        if(after) seen.add(after);
        if(seen.size>10000) throw new Error("Pagination limit exceeded");
      } while(!query&&after);
      if(!query||!validId(query.space_id)) throw new Error("Reference chip not found");
      const contracts=await call("retrieval_contracts",{});
      const profile=contracts.profiles.find(p=>p.spaces.length===1&&p.spaces[0]===query.space_id);
      if(!profile) throw new Error("No compatible embedding profile");
      const response=await call("retrieval_search",{request:{corpus_id:corpusId,profile_id:profile.id,queries:{[query.space_id]:{kind:"artifact",artifact_id:artifactId}},limit:limit+1}});
      if(response.partial!==false) throw new Error("Incomplete or unverified retrieval response");
      const unique=new Set([artifactId]);
      const matches=response.items.flatMap(item=>item.matches).filter(m=>{
        if(!validId(m.artifact_id)||!Number.isFinite(m.score)||unique.has(m.artifact_id))return false;
        unique.add(m.artifact_id);return true;
      }).slice(0,limit);
      return {status:"candidate_only",corpusId,profileId:profile.id,query:{artifactId,locator:query.locator},matches:matches.map(m=>({artifactId:m.artifact_id,score:m.score,locator:m.locator,evidence:`retrieval://${corpusId}/${m.artifact_id}`})),limitations:["Embedding similarity is not validated classification, crop identification, carbon measurement or credit evidence."]};
    },
    async readFinding(artifactId){
      if(!validId(artifactId)) throw new Error("Invalid GKB artifact");
      return call("gkb_get_artifact",{artifact_id:artifactId});
    }
  };
}
