"""Catalogue only; no credentials or observation downloads."""
import json,requests
from pathlib import Path
from shapely.geometry import shape
from shapely.ops import unary_union
from collections import defaultdict
from datetime import datetime,timezone
def main():
    grouped=defaultdict(list)
    for f in json.loads(Path("pilots/panama_nov2026.geojson").read_text())["features"]:grouped[f["properties"]["territory_id_proposed"]].append(shape(f["geometry"]))
    geoms={k:unary_union(v) for k,v in grouped.items()}
    out={}
    for p in ("ATL08QL","ATL03LL","ATL08"):
        out[p]={}
        for tid,g in geoms.items():
            try:
                r=requests.get("https://cmr.earthdata.nasa.gov/search/granules.json",params=[("short_name",p),("version","007"),("bounding_box",",".join(map(str,g.bounds))),("temporal",",2026-12-16T23:59:59Z"),("sort_key[]","-start_date"),("page_size",10)],timeout=45)
                r.raise_for_status()
                hits=r.json()["feed"]["entry"]
                out[p][tid]={"status":"ok","total":int(r.headers.get("CMR-Hits",len(hits))),"latest_candidates":[{"id":v["id"],"title":v.get("title"),"start":v.get("time_start"),"end":v.get("time_end")} for v in hits]}
            except Exception as e:out[p][tid]={"status":"error","type":type(e).__name__,"http_status":getattr(getattr(e,"response",None),"status_code",None)}
    Path("panama-icesat-latest.json").write_text(json.dumps(out,indent=2))
    print("LATEST_CANDIDATES",json.dumps(out),flush=True)
if __name__=="__main__":main()
