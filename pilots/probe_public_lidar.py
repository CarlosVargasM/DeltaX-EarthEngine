"""Preflight public Smithsonian LiDAR, no downloads of point clouds before coverage is verified."""
import json,requests
from pathlib import Path
from collections import defaultdict
from shapely.geometry import shape,Polygon
from shapely.ops import unary_union
from datetime import datetime,timezone
BASE="https://services2.arcgis.com/HRY6x8qt5qjGnAA9/ArcGIS/rest/services/Panama_LiDAR_geopackage/FeatureServer/0"
def get(url,params):
    r=requests.post(url,data=params,timeout=60) if url.endswith("/query") else requests.get(url,params=params,timeout=60);r.raise_for_status()
    d=r.json()
    if "error" in d:raise ValueError(str(d["error"]))
    return d
def probe_ign():
    root="https://sigigntg.anati.gob.pa"
    out={}
    for q in ("LiDAR","elevación","MDT","MDS","relieve","LAS","LAZ"):
        try:
            d=get(root+"/portal/sharing/rest/search",{"f":"json","q":q,"num":100})
            out[q]={"total":d.get("total"),"items":[{k:i.get(k) for k in ("id","title","type","url","access","snippet")} for i in d.get("results",[])]}
        except Exception as e:out[q]={"error":str(e)[:300]}
    base=root+"/arcgisserver/rest/services"
    try:
        d=get(base,{"f":"json"});out["root_services"]=d.get("services",[]);out["folders"]={}
        for folder in d.get("folders",[]):
            if folder.lower() in ("system","utilities","hosted"):continue
            try:out["folders"][folder]=get(base+"/"+folder,{"f":"json"}).get("services",[])
            except Exception as e:out["folders"][folder]={"error":str(e)[:300]}
    except Exception as e:out["directory_error"]=str(e)[:300]
    return out
def main():
    grouped=defaultdict(list)
    for f in json.loads(Path("pilots/panama_nov2026.geojson").read_text())["features"]:grouped[f["properties"]["territory_id_proposed"]].append(shape(f["geometry"]))
    out={"tested_utc":datetime.now(timezone.utc).isoformat(),"source":BASE,"territories":{}}
    try:
        meta=get(BASE,{"f":"json"});out["fields"]=[{"name":f["name"],"alias":f.get("alias")} for f in meta.get("fields",[])];out["description"]=meta.get("description")
        for tid,parts in grouped.items():
            try:
                g=unary_union(parts)
                from shapely.geometry.polygon import orient
                polys=[g] if g.geom_type=="Polygon" else list(g.geoms)
                rings=[]
                for p in polys:
                    p=orient(p,sign=-1.0)
                    rings.extend([list(p.exterior.coords)]+[list(r.coords) for r in p.interiors])
                geom=json.dumps({"rings":rings,"spatialReference":{"wkid":4326}})
                params={"f":"json","where":"1=1","geometry":geom,"geometryType":"esriGeometryPolygon","inSR":4326,"spatialRel":"esriSpatialRelIntersects"}
                ids=get(BASE+"/query",{**params,"returnIdsOnly":"true"}).get("objectIds") or []
                features=[]
                for i in range(0,len(ids),100):
                    d=get(BASE+"/query",{"f":"json","objectIds":",".join(map(str,ids[i:i+100])),"outFields":"*","returnGeometry":"false"})
                    features.extend(x["attributes"] for x in d.get("features",[]))
                if len(features)!=len(ids):raise ValueError("Incomplete catalogue response")
                out["territories"][tid]={"status":"ok","tile_count":len(ids),"tiles":features}
            except Exception as e:out["territories"][tid]={"status":"error","detail":str(e)[:500]}
    except Exception as e:out["error"]=str(e)[:500]
    out["ign"]=probe_ign()
    Path("panama-public-lidar-inventory.json").write_text(json.dumps(out,indent=2,ensure_ascii=False))
    print("PUBLIC_LIDAR_INVENTORY",json.dumps(out,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
