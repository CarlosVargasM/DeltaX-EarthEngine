"""Read-only NASA access probe: CMR metadata + 8-byte HDF5 signature. No bulk download."""
import json,os,sys
from pathlib import Path
import requests
from shapely.geometry import shape
from shapely.ops import unary_union
from collections import defaultdict
from urllib.parse import urlsplit
from datetime import datetime,timezone
START="2026-12-02T00:00:00Z";END="2026-12-16T23:59:59Z"
PRODUCTS=("ATL08QL","ATL03LL")
CMR="https://cmr.earthdata.nasa.gov/search/granules.json"
def query(product,geom):
    params={"short_name":product,"version":"007","bounding_box":",".join(map(str,geom.bounds)),"temporal":START+","+END,"page_size":2000}
    r=requests.get(CMR,params=params,timeout=45);r.raise_for_status()
    items=r.json()["feed"]["entry"];hits=int(r.headers.get("CMR-Hits",len(items)))
    if hits!=len(items):raise RuntimeError("Incomplete CMR result")
    return [{"id":g["id"],"title":g.get("title"),"start":g.get("time_start"),"end":g.get("time_end"),
      "links":[x["href"] for x in g.get("links",[]) if not x.get("inherited") and x.get("href","").startswith("https://") and urlsplit(x["href"]).path.lower().endswith(".h5") and (urlsplit(x["href"]).hostname or "").endswith((".nasa.gov",".nsidc.org"))]} for g in items]
def main():
    grouped=defaultdict(list)
    for f in json.loads(Path("pilots/panama_nov2026.geojson").read_text())["features"]:grouped[f["properties"]["territory_id_proposed"]].append(shape(f["geometry"]))
    geoms={k:unary_union(v) for k,v in grouped.items()}
    out={"start":START,"end":END,"tested_utc":datetime.now(timezone.utc).isoformat(),"products":{},"authentication":"not_tested","scope":"bounding-box candidate granules only; no assertion of in-polygon shots"}
    for p in PRODUCTS:
        item={"territories":{},"access":{"status":"not_tested"}};out["products"][p]=item
        for tid,g in geoms.items():
            try:
                candidates=query(p,g)
                item["territories"][tid]={"status":"catalog_ok","count":len(candidates),"candidates":candidates}
            except Exception as e:
                item["territories"][tid]={"status":"catalog_error","error_type":type(e).__name__,"http_status":getattr(getattr(e,"response",None),"status_code",None)}
    try:
        import earthaccess
        if not (os.getenv("EARTHDATA_TOKEN") or (os.getenv("EARTHDATA_USERNAME") and os.getenv("EARTHDATA_PASSWORD"))):
            out["authentication"]="missing_credentials"
        else:
            if os.getenv("EARTHDATA_TOKEN"):
                os.environ.pop("EARTHDATA_USERNAME",None);os.environ.pop("EARTHDATA_PASSWORD",None)
            auth=earthaccess.login(strategy="environment",persist=False)
            out["authentication"]="success" if auth.authenticated else "failed"
            if auth.authenticated:
                session=earthaccess.get_requests_https_session()
                for p,item in out["products"].items():
                    candidates={c["id"]:c for t in item["territories"].values() for c in t.get("candidates",[])}
                    if not candidates:
                        item["access"]["status"]="no_candidate_to_test";continue
                    links=[(c,u) for c in sorted(candidates.values(),key=lambda x:x["start"] or "",reverse=True) for u in c["links"]]
                    if not links:item["access"]["status"]="no_https_hdf5_link";continue
                    c,u=links[0]
                    try:
                        with session.get(u,headers={"Range":"bytes=0-7"},stream=True,timeout=45) as response:
                            # Never consume the full granule, even if the server ignores Range.
                            magic=response.raw.read(8) if response.status_code in (200,206) else b""
                            item["access"]={"status":"hdf5_signature_ok" if magic==b"\x89HDF\r\n\x1a\n" else "not_verified","http_status":response.status_code,"granule":c["title"],"observation_date":c["start"],"bytes_read":len(magic)}
                    except Exception as e:item["access"]={"status":"access_error","error_type":type(e).__name__}
    except Exception as e:out["authentication"]="failed";out["authentication_error_type"]=type(e).__name__
    finally:
        Path("panama-icesat-access-probe.json").write_text(json.dumps(out,indent=2,ensure_ascii=False))
        print("ACCESS_PROBE",json.dumps(out,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
