"""Institutional land-cover and ecological-zone numeric overlap, from canonical MRV polygons.
No new satellite engine, no raster/image download, no geometry archive is written.
"""
import argparse, hashlib, json, math, sys, tempfile, zipfile, time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import requests
import fiona
from pyproj import Transformer, CRS
from shapely.geometry import shape,box
from shapely.ops import transform,unary_union
from shapely import make_valid

AREA=Transformer.from_crs(4326,6933,always_xy=True).transform
PA_ITEM="https://www.arcgis.com/sharing/rest/content/items/"
PA_IDS=("79d799667f994308869d974cf9bee7ef","e71f7c461f154537be585f69cb284341")
PA_ZIP="https://sinia.gob.pa/datos/Cobertura_boscosa/CoberturaBoscosaUsoSuelo_2021_25k_SHP.zip"
GEZ_CATALOG="https://data.apps.fao.org/map/catalog/static/api/records/2fb209d0-fd34-4e5e-a3d8-a13c241eb61b"
GEZ_WRI="https://gfw2-data.s3.amazonaws.com/climate/carbon_model/fao_ecozones/fao_ecozones_fra_2000_continents_assigned_dissolved_FINAL_20180906.zip"
def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def get(url,params=None):
    r=requests.get(url,params=params,timeout=(12,45));r.raise_for_status()
    d=r.json()
    if d.get("error"): raise ValueError(str(d["error"])[:240])
    return d
def normalize(s):
    return str(s).strip() if s is not None else ""
def projected(g):
    if not g.is_valid: g=make_valid(g)
    return transform(AREA,g)
def summarize(aoi,features):
    """Distinct source labels, dissolve same labels; cross-label overlap ambiguous."""
    target=projected(aoi); by=defaultdict(list)
    for label,g in features:
        if g.is_empty or not aoi.intersects(g): continue
        clipped=target.intersection(projected(g))
        if not clipped.is_empty and clipped.area>0:
            by[normalize(label) or "__unlabelled__"].append(clipped)
    grouped={k:unary_union(v) for k,v in by.items()}
    conflicts=[]
    labels=sorted(grouped)
    for i,k in enumerate(labels):
        for j in labels[i+1:]:
            c=grouped[k].intersection(grouped[j])
            if c.area>0: conflicts.append(c)
    overlap=unary_union(conflicts)
    known={k:(g.difference(overlap).area/10000) for k,g in grouped.items()}
    unlabelled=known.pop("__unlabelled__",0.)
    total=target.area/10000
    duplicate=overlap.area/10000
    covered=sum(known.values())
    gap=total-covered-duplicate-unlabelled
    if gap < -max(1e-6,total*1e-8): raise ValueError("Overlap accounting mismatch")
    gap=max(0.,gap)
    return {"area_ha":total,"class_area_ha":{k:v for k,v in known.items() if v>0},
            "classified_ha":covered,"ambiguous_ha":duplicate,"unlabelled_ha":unlabelled,
            "uncovered_ha":gap,"coverage_pct":min(100.,covered/total*100),
            "status":"reference_available" if covered else "unavailable"}
def vector_query(url,meta,bounds):
    fields=meta.get("fields",[])
    oid=meta.get("objectIdField") or meta.get("objectIdFieldName") or next((f["name"] for f in fields if f["type"]=="esriFieldTypeOID"),None)
    names={f["name"].lower():f["name"] for f in fields if f["type"]=="esriFieldTypeString"}
    # Explicit source label fields, not generic numeric codes guessed from color.
    label=next((names[x] for x in ("class_name","clasif","cobertura","clase","class","leyenda","descripcio","descripcion","nombre","landuse","land_use") if x in names),None)
    if not label:
        display=meta.get("displayField")
        if display in names.values(): label=display
    if not oid or not label: raise ValueError("Source class field unresolved: "+str(list(names)))
    w,s,e,n=bounds
    query={"f":"json","where":"1=1","geometry":json.dumps(dict(xmin=w,ymin=s,xmax=e,ymax=n,spatialReference={"wkid":4326})),"geometryType":"esriGeometryEnvelope","inSR":4326,"spatialRel":"esriSpatialRelIntersects","returnIdsOnly":"true"}
    ids=get(url+"/query",query).get("objectIds") or []
    ids=sorted(set(ids))
    fs=[]
    for i in range(0,len(ids),50):
        part=ids[i:i+50]
        j=get(url+"/query",{"f":"geojson","objectIds":",".join(map(str,part)),"returnGeometry":"true","outSR":4326,"outFields":oid+","+label})
        if j.get("exceededTransferLimit") or len(j.get("features",[]))!=len(part): raise ValueError("Incomplete feature response")
        if {f["properties"][oid] for f in j["features"]}!=set(part): raise ValueError("Feature IDs do not match")
        fs.extend(j["features"])
    return [(f["properties"].get(label),shape(f["geometry"])) for f in fs if f.get("geometry")],{"feature_count":len(fs),"feature_sha256":digest(fs),"label_field":label,"query_layer":url}
def download_zip(url,target):
    h=hashlib.sha256()
    with requests.get(url,stream=True,timeout=(15,90)) as r:
        r.raise_for_status()
        with open(target,"wb") as f:
            for c in r.iter_content(1024*1024):
                f.write(c);h.update(c)
    if not zipfile.is_zipfile(target): raise ValueError("Not a ZIP dataset")
    return h.hexdigest()
def read_zip_vectors(path,aois,kind):
    with zipfile.ZipFile(path) as z:
        names=[n for n in z.namelist() if n.lower().endswith(".shp") and not n.startswith("__MACOSX")]
    if len(names)!=1: raise ValueError("Unexpected shapefile layer count: "+str(names)[:200])
    with fiona.open("zip://"+str(path)+"!"+names[0]) as src:
        props=src.schema["properties"]; columns={k.lower():k for k in props}
        priorities=("class_name","clasif","cobertura","clase","class","leyenda","descripcio","descripcion","nombre","landuse","land_use") if kind=="PA" else ("gez_term","gez_name","gezname","gez_code","gezcode","gez","ecozone","eco_zone","ecozones","name")
        label=next((columns[k] for k in priorities if k in columns),None)
        if label is None: raise ValueError("Unresolved source label field: "+str(list(props)))
        to_src=Transformer.from_crs(4326,CRS.from_user_input(src.crs),always_xy=True).transform
        to_ll=Transformer.from_crs(CRS.from_user_input(src.crs),4326,always_xy=True).transform
        items={}
        for tid,g in aois.items():
            bounds=transform(to_src,g).bounds
            fs=[(f["properties"][label],transform(to_ll,shape(f["geometry"]))) for f in src.filter(bbox=bounds) if f.get("geometry")]
            items[tid]=fs
        return items,{"layer":names[0],"label_field":label,"fields":list(props),"crs":str(src.crs)}
def pa_source(aois,tmp):
    errors=[]
    # Two publicly documented ArcGIS items; use only actual polygon layers.
    for i in PA_IDS:
        try:
            item=get(PA_ITEM+i,{"f":"json"})
            url=item.get("url")
            if not url or item.get("access")!="public": raise ValueError("No public service URL")
            top=get(url,{"f":"json"})
            choices=[(url,top)] if top.get("geometryType")=="esriGeometryPolygon" else []
            for row in top.get("layers",[]):
                u=url.rstrip("/")+"/"+str(row["id"])
                m=get(u,{"f":"json"})
                if m.get("geometryType")=="esriGeometryPolygon": choices.append((u,m))
            if len(choices)!=1: raise ValueError("No unique polygon layer")
            u,m=choices[0]
            result={};e={}
            for tid,g in aois.items(): result[tid],e[tid]=vector_query(u,m,g.bounds)
            return result,{"status":"available","source_url":u,"item":i,"reference_year":2021,"scale":"1:25000","queries":e,"failed_alternatives":errors}
        except Exception as exc: errors.append(str(exc)[:300])
    try:
        p=tmp/"pa.zip"; sha=download_zip(PA_ZIP,p)
        result,e=read_zip_vectors(p,aois,"PA")
        return result,{"status":"available","source_url":PA_ZIP,"reference_year":2021,"scale":"1:25000","sha256":sha,**e,"failed_alternatives":errors}
    except Exception as exc:
        return {},{"status":"unavailable","source_url":PA_ZIP,"errors":errors+[str(exc)[:400]],"reference_year":2021}
def zones_source(aois,tmp):
    # Catalog may expose public download URLs. Record its status, but do not
    # follow private or authenticated references. WRI processed FRA 2000 is a
    # separately named fallback, not misrepresented as 2010.
    e={"catalog":GEZ_CATALOG}
    try:
        r=requests.get(GEZ_CATALOG,timeout=(10,20));r.raise_for_status()
        e["catalog_status"]="available";e["catalog_sha256"]=hashlib.sha256(r.content).hexdigest()
    except Exception as exc: e["catalog_error"]=str(exc)[:250]
    try:
        p=tmp/"gez.zip";sha=download_zip(GEZ_WRI,p)
        result,m=read_zip_vectors(p,aois,"GEZ")
        return result,{"status":"available","source_url":GEZ_WRI,"reference_year":2000,"source":"FAO FRA 2000 ecological zones processed by WRI (2018)","sha256":sha,**e,**m}
    except Exception as exc: return {},{"status":"unavailable","source_url":GEZ_WRI,"error":str(exc)[:400],**e}
def collect(root,ids=None,reuse_landcover=None):
    sys.path.insert(0,str(root/"engine"))
    from master_aoi import area_of_interest,geometry_sha256
    from marn_vegetation import polygons,P
    master_raw=(root/"engine/DeltaX-Master-Geometries.json").read_bytes()
    master=json.loads(master_raw)
    rows=json.loads((root/"engine/DeltaX-Master-Cooperatives.json").read_text())
    rows={r["id"]:r for r in rows if ids is None or r["id"] in ids}
    if ids and set(ids)!=set(rows): raise ValueError("Unknown MRV territory")
    aois={tid:area_of_interest(tid,root=root)[1] for tid in rows}
    sv={tid:g for tid,g in aois.items() if rows[tid]["country"]=="SV"}
    pa={tid:g for tid,g in aois.items() if rows[tid]["country"]=="PA"}
    old=json.loads(reuse_landcover.read_text()) if reuse_landcover else None
    if old and (old.get("schema")!="deltax.forest-reference-strata/1" or old.get("master_sha256")!=hashlib.sha256(master_raw).hexdigest() or any(tid not in old["territories"] or old["territories"][tid]["geometry_sha256"]!=geometry_sha256(tid,master) for tid in rows)):
        raise ValueError("Cannot reuse land cover from a different canonical master")
    def marn(tid,g):
        step=float(P["marn_window_degrees"]); w,s,e,n=g.bounds
        fs={}
        try:
            for x in range(math.floor(w/step),math.ceil(e/step)):
                for y in range(math.floor(s/step),math.ceil(n/step)):
                    b=(x*step,y*step,(x+1)*step,(y+1)*step)
                    if not g.intersects(box(*b)): continue
                    for f in polygons(b): fs[f["properties"]["objectid"]]=f
            features=[(f["properties"].get("cobertura"),shape(f["geometry"])) for f in fs.values() if f.get("geometry")]
            evidence={"status":"available","feature_count":len(features),"feature_sha256":digest([fs[k] for k in sorted(fs)])}
            return tid,features,evidence
        except Exception as exc: return tid,[],{"status":"unavailable","error":str(exc)[:300]}
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(max_workers=6) as pool:
        tmp=Path(t); p=pool.submit(pa_source,pa,tmp) if pa and not old else None;z=pool.submit(zones_source,aois,tmp)
        jobs=[pool.submit(marn,tid,g) for tid,g in sv.items()] if not old else []
        ss={};se={}
        for j in jobs:
            tid,f,e=j.result();ss[tid]=f;se[tid]=e
        ps,pe=p.result() if p else ({},{"status":"not_requested"});zs,ze=z.result()
    data={}
    for tid,g in aois.items():
        country=rows[tid]["country"]
        if country=="SV": land=ss.get(tid,[]);source="marn"
        elif country=="PA":land=ps.get(tid,[]);source="panama_2021"
        else:land=[];source=None
        data[tid]={"name":rows[tid]["name"],"country":country,"activity":rows[tid].get("activity"),
                   "geometry_sha256":geometry_sha256(tid,master),"land_cover_source":source,
                   "land_cover":old["territories"][tid]["land_cover"] if old else summarize(g,land),"ecological_zone":summarize(g,zs.get(tid,[]))}
    return {"schema":"deltax.forest-reference-strata/1","retrieved_at":datetime.now(timezone.utc).isoformat(),
        "master_sha256":hashlib.sha256(master_raw).hexdigest(),"area_crs":"EPSG:6933",
        "sources":{"marn":old["sources"]["marn"] if old else {"source_url":P["marn_ecosystem_url"],"reference_year":None,"scale":None,"temporal_scope":"undated_context_only","queries":se},
                   "panama_2021":old["sources"]["panama_2021"] if old else pe,"gez":ze},
        "landcover_original_retrieved_at":old.get("landcover_original_retrieved_at") or old["retrieved_at"] if old else None,
        "scope":"Mapped reference only; no current field verification, origin or shade inference; no satellite observations acquired. Independent land cover and ecozone marginal areas, not their joint intersection.",
        "territories":data}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--mrv-root",type=Path,required=True);p.add_argument("--territory",nargs="+");p.add_argument("--out",type=Path,required=True);p.add_argument("--reuse-landcover",type=Path)
    a=p.parse_args();r=collect(a.mrv_root.resolve(),a.territory,a.reuse_landcover);a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"territories":{k:{"land":v["land_cover"]["coverage_pct"],"gez":v["ecological_zone"]["coverage_pct"]} for k,v in r["territories"].items()},"sources":{k:{x:y for x,y in v.items() if x!="queries"} for k,v in r["sources"].items()}},ensure_ascii=False))
if __name__=="__main__": main()
