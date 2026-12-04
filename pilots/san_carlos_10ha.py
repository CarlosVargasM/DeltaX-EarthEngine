"""One-off technical pilot. No MRV integration or environmental calculations."""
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

def fetch(url,limit):
    from urllib.parse import urlsplit
    p=urlsplit(url)
    if p.scheme!="https" or p.hostname!="earthengine.googleapis.com":
        raise ValueError("Unexpected download host")
    with urlopen(url,timeout=90) as response:
        data=response.read(limit+1)
    if len(data)>limit:
        raise ValueError("Download exceeded limit")
    return data

def check_png(image,params):
    data=fetch(image.getThumbURL(params),8*1024*1024)
    with Image.open(io.BytesIO(data)) as im:
        if im.format!="PNG":
            raise ValueError("Expected PNG")
        im.load()
        if im.width<1 or im.height<1:
            raise ValueError("Empty image")
        return {"width":im.width,"height":im.height,"bytes":len(data)}

def check_tiff(image,region):
    data=fetch(image.select("B4").clip(region).getDownloadURL({"region":region,"scale":10,"crs":"EPSG:4326","format":"GEO_TIFF","filePerBand":False}),32*1024*1024)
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
    for label,bands in [("NATURAL_RGB",["B4","B3","B2"]),("FALSE_RGB",["B8","B4","B3"]),("SINGLE_BAND",["B8"])]:
        stage(label,lambda bands=bands:check_png(scene.clip(region),{"region":region.bounds(),"bands":bands,"min":0,"max":3000,"dimensions":512,"format":"png"}))
    def relief():
        dem=ee.Image("USGS/SRTMGL1_003").select("elevation")
        return dem.reduceRegion(reducer=ee.Reducer.minMax().combine(reducer2=ee.Reducer.count(),sharedInputs=True),geometry=region,scale=30,maxPixels=1000000,bestEffort=False).getInfo()
    stage("SRTM_RELIEF_INPUT",relief)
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
    stage("GEOTIFF",lambda:check_tiff(scene,region))
    print("FAILED_STAGES",json.dumps(failures),flush=True)
    if failures:
        raise SystemExit(1)

if __name__=="__main__":
    run()
