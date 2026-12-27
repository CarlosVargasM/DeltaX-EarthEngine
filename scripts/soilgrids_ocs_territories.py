"""Shared SoilGrids 2.0 direct OCS 0–30cm polygon summary; numeric JSON only.

Reuse existing SoilGrids WCS transport and MRV master geometry reader. No
satellite images or TIFFs are written. The product is a static model prediction.
"""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
from rasterio.io import MemoryFile
from rasterio.windows import from_bounds
from shapely.geometry import box
from shapely.ops import transform
from shapely.prepared import prep
from pyproj import Transformer
from soilgrids_archive import coverage_url, download

SOURCE="ISRIC SoilGrids 2.0 OCS"
DOC="https://maps.isric.org/generated/soilgrids/ocs.html"
# Raw OCS t/ha; provider documentation identifies this exact layer and unit.
# No extra divisor or second fragment correction on the direct stock product.
LAYER="ocs_0-30cm_mean"
AREA_PROJECT=Transformer.from_crs("EPSG:4326","EPSG:6933",always_xy=True).transform

def hectares(g):
    return transform(AREA_PROJECT,g).area/10000

def raster(content):
    with MemoryFile(content) as m,m.open() as d:
        if not d.crs or d.crs.to_epsg()!=4326 or d.transform.b or d.transform.d:
            raise ValueError("Expected WCS geographic unrotated grid")
        # Retain GDAL masks, but use independent pH mask too: the WCS can encode
        # areas outside the soil mask as zero.
        arr=d.read(1,masked=True).astype("float64").filled(np.nan)
        return arr,d.transform

def summarize(g,ocs,ph,affine):
    if ocs.shape!=ph.shape:
        raise ValueError("OCS and mask grids are not aligned")
    if not g.is_valid or g.is_empty:
        raise ValueError("Invalid/empty canonical geometry")
    projected=transform(AREA_PROJECT,g)
    total=projected.area/10000
    if total<=0:
        raise ValueError("Empty territory area")
    window=from_bounds(*g.bounds,transform=affine)
    c0=max(0,math.floor(window.col_off));c1=min(ocs.shape[1],math.ceil(window.col_off+window.width))
    r0=max(0,math.floor(window.row_off));r1=min(ocs.shape[0],math.ceil(window.row_off+window.height))
    covered=stock=intersection_area=0.0; cells=valid=0; fast=prep(projected)
    for i in range(r0,r1):
        for j in range(c0,c1):
            x0,y0=affine*(j,i);x1,y1=affine*(j+1,i+1)
            pixel=transform(AREA_PROJECT,box(min(x0,x1),min(y0,y1),max(x0,x1),max(y0,y1)))
            if not fast.intersects(pixel): continue
            h=(pixel.area if fast.contains(pixel) else projected.intersection(pixel).area)/10000
            if h<=0: continue
            cells+=1;intersection_area+=h
            v=ocs[i,j];mask=ph[i,j]
            # Valid soils: positive pH, whose units are deci-pH. Explicit 0 OCS is
            # allowed only where the independent soil mask is valid.
            if not np.isfinite(v) or v<0 or v>=32767 or not np.isfinite(mask) or not 0<mask<=140:
                continue
            valid+=1;covered+=h;stock+=v*h
    # No extrapolation of unobserved support: distinguish partial coverage.
    # Tolerance is numerical only (~0.0001% of area or 0.0001 ha).
    tol=max(1e-4,total*1e-6)
    if abs(intersection_area-total)>tol and intersection_area>total+tol:
        raise ValueError("Overlapping raster support")
    complete=covered>0 and abs(covered-total)<=tol
    return dict(geometry_area_ha=total,intersected_area_ha=intersection_area,covered_ha=covered,
                coverage_pct=100*min(covered,total)/total,intersecting_cells=cells,valid_cells=valid,
                status="complete_modelled" if complete else "partial_modelled" if covered else "unavailable",
                covered_soil_tC=stock if covered else None,covered_mean_tC_ha=stock/covered if covered else None,
                territorial_soil_tC=stock if complete else None)

def collect(mrv_root,ids=None):
    # Canonical spatial support remains in MRV, never recompute or replace it.
    sys.path.insert(0,str(mrv_root/"engine"))
    from master_aoi import area_of_interest,geometry_sha256
    master_raw=(mrv_root/"engine/DeltaX-Master-Geometries.json").read_bytes()
    master=json.loads(master_raw)
    rows=json.loads((mrv_root/"engine/DeltaX-Master-Cooperatives.json").read_text())
    selected={r["id"]:r for r in rows if ids is None or r["id"] in ids}
    if ids and set(ids)!=set(selected): raise ValueError("Unknown territory in MRV")
    groups={}
    for tid, row in selected.items():
        _,geom=area_of_interest(tid,root=mrv_root)
        groups.setdefault(row["country"],[]).append((tid,geom,row))
    found={};evidence={}
    for country, group in groups.items():
        bounds=[g.bounds for _,g,_ in group];pad=.01
        bounds=(min(x[0] for x in bounds)-pad,min(x[1] for x in bounds)-pad,
                max(x[2] for x in bounds)+pad,max(x[3] for x in bounds)+pad)
        try:
            ocs_url=coverage_url("ocs","0-30","mean",bounds)
            ph_url=coverage_url("phh2o","0-5","mean",bounds)
            oc_raw=download(ocs_url);ph_raw=download(ph_url)
            oc,aff=raster(oc_raw);ph,ph_aff=raster(ph_raw)
            if oc.shape!=ph.shape or not aff.almost_equals(ph_aff,precision=1e-10):
                raise ValueError("Provider grids do not align")
            evidence[country]={"ocs_sha256":hashlib.sha256(oc_raw).hexdigest(),
                               "mask_sha256":hashlib.sha256(ph_raw).hexdigest(),
                               "ocs_url":ocs_url,"mask_url":ph_url,"grid_shape":list(oc.shape),
                               "grid_transform":list(aff)[:6],"status":"available"}
            for tid,g,row in group:
                found[tid]={"name":row["name"],"geometry_sha256":geometry_sha256(tid,master),**summarize(g,oc,ph,aff)}
        except Exception as exc:
            evidence[country]={"status":"unavailable","error":f"{type(exc).__name__}: {exc}"[:500]}
            # Preserve explicit absence for every affected territory; never substitute zero.
            for tid,g,row in group:
                found[tid]={"name":row["name"],"geometry_sha256":geometry_sha256(tid,master),
                    "geometry_area_ha":hectares(g),"covered_ha":0,"coverage_pct":0,"status":"unavailable",
                    "covered_soil_tC":None,"covered_mean_tC_ha":None,"territorial_soil_tC":None}
    return {"schema":"deltax.soilgrids-ocs-polygons/1","source":SOURCE,"source_url":DOC,"source_doi":"10.5194/soil-7-217-2021",
        "source_license":"CC BY 4.0","layer":LAYER,"unit":"tC/ha","depth_cm":30,
        "retrieved_at":datetime.now(timezone.utc).isoformat(),"temporal_scope":"static_soil_prediction_not_annual",
        "native_resolution_m":250,"output_grid":"WCS EPSG:4326 geographic; area intersection EPSG:6933",
        "master_sha256":hashlib.sha256(master_raw).hexdigest(),"source_requests":evidence,
        "coarse_fragment_correction":"direct ISRIC stock product; do not correct again",
        "uncertainty":"No joint stock uncertainty calculated; marginal grid quantiles do not establish covariance.",
        "territories":found}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mrv-root",type=Path,required=True)
    p.add_argument("--territory",nargs="+")
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    r=collect(a.mrv_root.resolve(),a.territory)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v["status"] for k,v in r["territories"].items()}))
if __name__=="__main__":
    main()
