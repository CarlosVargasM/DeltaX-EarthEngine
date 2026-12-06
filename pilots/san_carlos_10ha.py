"""Independent GEE pilot; same fixed polygon and approved mathematical model."""
import hashlib
import io
import json
import os
import re
from datetime import date, datetime, timezone, timedelta
from urllib.request import urlopen
import ee
import google.auth
from google.auth.transport.requests import Request
from PIL import Image
import rasterio
from rasterio.io import MemoryFile

SOURCE="https://raw.githubusercontent.com/CarlosVargasM/DeltaX-MRV/f728df9177d7c29716c5ace44acdf57329f30b00/engine/sql/026_pilot_scope.sql"
SOURCE_BLOB="52b6560897cf0e31746d3aa97d1e331821678e7e"
S2="COPERNICUS/S2_SR_HARMONIZED"
S1="COPERNICUS/S1_GRD"
L8="LANDSAT/LC08/C02/T1_L2"
L9="LANDSAT/LC09/C02/T1_L2"
GEDI="LARSE/GEDI/GEDI02_A_002_MONTHLY"
START=date(2025,12,1)
END=min(date(2027,1,1),datetime.now(timezone.utc).date()+timedelta(days=1))

def next_month(d):
    return date(d.year+(d.month==12),d.month%12+1,1)

def source_geometry():
    with urlopen(SOURCE,timeout=30) as response:
        raw=response.read(65537)
    if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=SOURCE_BLOB:
        raise ValueError("Pilot source snapshot mismatch")
    match=re.search(r"VALUES \('PILOT-10HA',10,'([^']+)','2026-12-02','active'\)",raw.decode())
    if not match:
        raise ValueError("Pilot geometry not found")
    geometry=json.loads(match.group(1))
    if geometry["type"]!="Polygon":
        raise ValueError("Expected exact Polygon")
    return geometry

def pixel_grid(polygon,scale=10):
    import math
    from rasterio.warp import transform_bounds
    ring=polygon["coordinates"][0]
    w,s,e,n=min(p[0] for p in ring),min(p[1] for p in ring),max(p[0] for p in ring),max(p[1] for p in ring)
    w,s,e,n=transform_bounds("EPSG:4326","EPSG:32616",w,s,e,n)
    w=math.floor(w/scale)*scale
    n=math.ceil(n/scale)*scale
    return {"dimensions":{"width":math.ceil((e-w)/scale),"height":math.ceil((n-s)/scale)},
            "affineTransform":{"scaleX":scale,"shearX":0,"translateX":w,"shearY":0,"scaleY":-scale,"translateY":n},
            "crsCode":"EPSG:32616"}

def check_png(image,grid,bands):
    data=ee.data.computePixels({"expression":image.visualize(bands=bands,min=0,max=3000),"fileFormat":"PNG","grid":grid})
    with Image.open(io.BytesIO(data)) as im:
        if im.format!="PNG":
            raise ValueError("Expected PNG")
        im.load()
        if im.width<1 or im.height<1:
            raise ValueError("Empty image")
        return {"width":im.width,"height":im.height,"bytes":len(data)}

def check_tiff(image,grid):
    data=ee.data.computePixels({"expression":image.select("B4"),"fileFormat":"GEO_TIFF","grid":grid})
    with MemoryFile(data) as mem, mem.open() as ds:
        if not ds.crs or ds.count!=1 or not ds.width or not ds.height:
            raise ValueError("Invalid georeferenced raster")
        return {"crs":str(ds.crs),"width":ds.width,"height":ds.height,"bands":ds.count,"bytes":len(data)}

def run():
    polygon=source_geometry()
    credentials,_=google.auth.default(scopes=["https://www.googleapis.com/auth/earthengine","https://www.googleapis.com/auth/cloud-platform"])
    credentials.refresh(Request())
    ee.Initialize(credentials=credentials,project=os.environ["GEE_PROJECT_ID"])
    region=ee.Geometry(polygon,proj="EPSG:4326",geodesic=False)
    grid=pixel_grid(polygon)
    area=region.area(maxError=0.1).getInfo()/10000
    if abs(area-10)>0.15:
        raise ValueError("Pilot area mismatch")
    print("Pilot: PILOT-10HA; declared area: 10 ha; GEE area ha:",round(area,6),flush=True)
    print("Period:",START.isoformat(),END.isoformat(),"(end exclusive; current month partial)",flush=True)
    failures=[]
    def stage(name,operation):
        try:
            result=operation()
            print(name, json.dumps(result,ensure_ascii=False),flush=True)
            return result
        except Exception as exc:
            failures.append(name)
            # Do not emit signed URLs, coordinates or credentials in public logs.
            print(name,"FAILED",type(exc).__name__,flush=True)
            return None
    def collection_counts():
        result=[]
        collections={k:ee.ImageCollection(v).filterBounds(region) for k,v in {"Sentinel-2":S2,"Sentinel-1":S1,"Landsat-8":L8,"Landsat-9":L9}.items()}
        d=START
        while d<END:
            e=min(next_month(d),END)
            counts=ee.Dictionary({k:c.filterDate(d.isoformat(),e.isoformat()).size() for k,c in collections.items()}).getInfo()
            result.append({"month":d.strftime("%Y-%m"),**counts})
            d=e
        return result
    stage("MONTHLY_COUNTS",collection_counts)
    collection=ee.ImageCollection(S2).filterBounds(region).filterDate(START.isoformat(),END.isoformat()).sort("CLOUDY_PIXEL_PERCENTAGE")
    scene=ee.Image(collection.first())
    def statistics():
        red=scene.select("B4").clip(region)
        reducer=ee.Reducer.minMax().combine(reducer2=ee.Reducer.mean().unweighted(),sharedInputs=True).combine(reducer2=ee.Reducer.count(),sharedInputs=True)
        return red.reduceRegion(reducer=reducer,geometry=region,scale=10,maxPixels=1000000,bestEffort=False).getInfo()
    stage("BAND_STATISTICS",statistics)
    def monthly_values():
        rows=[]
        d=START
        reducer=ee.Reducer.minMax().combine(reducer2=ee.Reducer.mean().unweighted(),sharedInputs=True).combine(reducer2=ee.Reducer.count(),sharedInputs=True)
        while d<END:
            e=min(next_month(d),END)
            c=ee.ImageCollection(S2).filterBounds(region).filterDate(d.isoformat(),e.isoformat()).select(["B4","B8"])
            count=c.size().getInfo()
            values={}
            if count:
                # Monthly median composite of stored values; use native masks only.
                values=c.median().reduceRegion(reducer=reducer,geometry=region,crs="EPSG:32616",scale=10,maxPixels=1000000,bestEffort=False).getInfo()
            rows.append({"month":d.strftime("%Y-%m"),"scenes":count,**values})
            d=e
        return rows
    stage("MONTHLY_BAND_VALUES",monthly_values)
    def monthly_biomass():
        import numpy as np
        from rasterio.features import geometry_mask
        from rasterio.warp import transform_geom
        from rasterio.transform import Affine
        # Independent monthly selection, no dates or scene IDs imported from MRV.
        offset,multiplier,carbon_fraction,ratio=0.2,80,0.47,44/12
        a=grid["affineTransform"]
        transform=Affine(a["scaleX"],0,a["translateX"],0,a["scaleY"],a["translateY"])
        shape=(grid["dimensions"]["height"],grid["dimensions"]["width"])
        inside=geometry_mask([transform_geom("EPSG:4326",grid["crsCode"],polygon)],out_shape=shape,transform=transform,invert=True)
        total=int(inside.sum())
        if not total:raise ValueError("Empty pixel-center support")
        cell_ha=abs(transform.a*transform.e)/10000
        rows=[];previous=None;d=START
        while d<END:
            e=min(next_month(d),END)
            row={"month":d.strftime("%Y-%m"),"date":None,"scene_id":None,"partial":e<next_month(d),"status":"no_data","area_ha":None,"biomass_t":None,"co2_t":None,"delta_biomass_t":None,"delta_co2_t":None,"common_ha":None,"attempts":[]}
            c=ee.ImageCollection(S2).filterBounds(region).filterDate(d.isoformat(),e.isoformat()).sort("system:time_start",False)
            count=c.size().getInfo()
            row["catalogue_count"]=count
            if count>100:raise ValueError("Catalogue exceeds pilot limit")
            current=None
            items=c.toList(count) if count else None
            for i in range(count):
                im=ee.Image(items.get(i))
                meta=im.toDictionary(["system:index","system:time_start","PRODUCT_ID"]).getInfo()
                raw=im.select(["B4","B8","SCL"]).toInt32().unmask(-9999,sameFootprint=False)
                data=ee.data.computePixels({"expression":raw,"fileFormat":"GEO_TIFF","grid":grid})
                with MemoryFile(data) as mem,mem.open() as ds:
                    red,nir,scl=ds.read().astype(float)
                spectral=inside & np.isin(scl,[4,5]) & (red>=0) & (nir>=0) & ((red+nir)>0)
                ndvi=np.full(shape,np.nan)
                ndvi[spectral]=(nir[spectral]-red[spectral])/(nir[spectral]+red[spectral])
                negative=int((spectral & (ndvi<0)).sum())
                valid=spectral & (ndvi>=0)
                n=int(valid.sum());den=int(spectral.sum())
                counts={str(int(k)):int(v) for k,v in zip(*np.unique(scl[inside],return_counts=True))}
                day=datetime.fromtimestamp(meta["system:time_start"]/1000,timezone.utc).date().isoformat()
                evidence={"date":day,"scene_id":meta["system:index"],"product_id":meta.get("PRODUCT_ID"),"ndvi_coverage":n/total,"negative_percent":100*negative/den if den else None,"scl_pixels":counts,"cloud_shadow_ha":float((inside & np.isin(scl,[3,8,9,10])).sum()*cell_ha),"water_ha":float((inside & (scl==6)).sum()*cell_ha)}
                row["attempts"].append(evidence)
                if n/total<0.70:continue
                density=(ndvi-offset)*multiplier
                valid &= density>=0
                if not valid.any():continue
                current=np.where(valid,density*cell_ha,np.nan)
                b=float(np.nansum(current))
                row.update(evidence,status="calculated",area_ha=float(valid.sum()*cell_ha),biomass_t=b,co2_t=b*carbon_fraction*ratio,excluded_grid_ha=float((total-valid.sum())*cell_ha))
                if previous is not None:
                    common=np.isfinite(previous)&np.isfinite(current)
                    if common.any():
                        delta=float((current[common]-previous[common]).sum())
                        row.update(common_ha=float(common.sum()*cell_ha),delta_biomass_t=delta,delta_co2_t=delta*carbon_fraction*ratio)
                break
            rows.append(row)
            previous=current
            d=e
        return {"model":"SQL056 v2","selection":"Independent GEE monthly catalogue; latest scene passing NDVI coverage; no MRV dates","grid":"10 m EPSG:32616 pixel centers","total_pixel_area_ha":total*cell_ha,"geometry_area_ha":area,"coverage_rule":"SCL 4,5; nonnegative NDVI; 70% coverage; exclude negative model outputs; no infilling","months":rows,"note":"SCL masks are preliminary; roads and paths are not separately identified by SCL. No road-specific subtraction or six-indicator audit; common pixels within GEE only. Estimated stock, not certified."}
    monthly_result=stage("MONTHLY_BIOMASS_CO2",monthly_biomass)
    if monthly_result is not None:
        def parallel():
            from random_forest_parallel import run as run_rf
            run_rf(region,polygon,monthly_result,pixel_grid)
            return {"output":"rf-parallel/parallel-results.json","original_unchanged":True}
        stage("RANDOM_FOREST_PARALLEL",parallel)
    else:
        from pathlib import Path
        output=Path("rf-parallel");output.mkdir(exist_ok=True)
        (output/"parallel-results.json").write_text(json.dumps({"status":"blocked","reason":"Original scene selection unavailable; no RF results fabricated"}))

    for label,bands in [("NATURAL_RGB",["B4","B3","B2"]),("FALSE_RGB",["B8","B4","B3"]),("SINGLE_BAND",["B8"])]:
        stage(label,lambda bands=bands:check_png(scene.clip(region),grid,bands))
    def relief():
        dem=ee.Image("USGS/SRTMGL1_003").select("elevation")
        return dem.reduceRegion(reducer=ee.Reducer.minMax().combine(reducer2=ee.Reducer.count(),sharedInputs=True),geometry=region,scale=30,maxPixels=1000000,bestEffort=False).getInfo()
    stage("SRTM_RELIEF_INPUT",relief)
    def relief_3d():
        import numpy as np
        import plotly.graph_objects as go
        dem=ee.Image("USGS/SRTMGL1_003").select("elevation").clip(region).unmask(-9999)
        pixels=ee.data.computePixels({"expression":dem,"fileFormat":"GEO_TIFF","grid":pixel_grid(polygon,30)})
        with MemoryFile(pixels) as mem,mem.open() as ds:
            raw=ds.read(1).astype(float)
            raw[raw==-9999]=np.nan
            x=[ds.transform.c+(i+0.5)*ds.transform.a for i in range(ds.width)]
            y=[ds.transform.f+(i+0.5)*ds.transform.e for i in range(ds.height)]
            count=int(np.isfinite(raw).sum())
            if count<4:
                raise ValueError("Insufficient elevation observations")
            fig=go.Figure(go.Surface(x=x,y=y,z=raw,connectgaps=False,colorscale="Earth"))
            fig.update_layout(scene={"xaxis_title":"UTM east (m)","yaxis_title":"UTM north (m)","zaxis_title":"Elevation (m)","aspectmode":"data"})
            html=fig.to_html(full_html=True,include_plotlyjs=True)
            if "Plotly.newPlot" not in html:
                raise ValueError("Surface output invalid")
            return {"width":ds.width,"height":ds.height,"valid_cells":count,"html_bytes":len(html.encode()),"crs":str(ds.crs),"note":"Generated in memory; no browser interaction test or public data artifact."}
    stage("SRTM_3D_SURFACE",relief_3d)
    def lidar():
        coll=ee.ImageCollection(GEDI).filterBounds(region).filterDate(START.isoformat(),END.isoformat())
        def filtered(image):
            h=image.select("rh98")
            return h.updateMask(image.select("quality_flag").eq(1)).updateMask(image.select("degrade_flag").eq(0)).updateMask(h.gte(0))
        count=coll.size().getInfo()
        if not count:
            return {"monthly_rasters":0,"valid_cell_months":0}
        c=coll.map(filtered).count()
        total=c.reduceRegion(reducer=ee.Reducer.sum(),geometry=region,scale=25,maxPixels=1000000,bestEffort=False).getInfo().get("rh98")
        return {"monthly_rasters":count,"valid_cell_months":total or 0,"note":"Not unique shots; no interpolation or inferred tree height"}
    stage("GEDI_COVERAGE",lidar)
    stage("GEOTIFF",lambda:check_tiff(scene.clip(region),grid))
    print("FAILED_STAGES",json.dumps(failures),flush=True)
    if failures:
        raise SystemExit(1)

if __name__=="__main__":
    run()
