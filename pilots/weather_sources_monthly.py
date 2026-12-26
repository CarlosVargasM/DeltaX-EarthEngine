"""Monthly weather observations for a territory of the DeltaX master; UTC and native grid."""
import calendar
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ee
import numpy as np
import xarray as xr
import google.auth
from google.auth.transport.requests import Request
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from territorial_stock import load_territories

UTC = timezone.utc
PARDIG = "projects/gcp-public-data-weathernext/assets/PARDIG_1_NRT"
COLD_K = 235.0  # exploratory cold IR proxy, not validated cloud fraction
LICENSE = "CC BY 4.0; Google LLC experimental datasets"

def frame_times(start,end,step):
    return [start+timedelta(minutes=step*i) for i in range(int((end-start).total_seconds()//(60*step)))]

def read_frames(source, times, center):
    bucket = "satweave_1" if source=="satweave" else "pardig_1"
    prefix = "zarr" if source=="satweave" else "NRT/zarr"
    store = "mosaic.zarr" if source=="satweave" else "predictions.zarr"
    band = "mosaic_11200_nm" if source=="satweave" else "precipitation"
    def read(t):
        try:
            stamp=t.strftime("%Y%m%dT%H%M%S")
            uri=f"gs://{bucket}/{prefix}/2026_to_present/{stamp}/{store}"
            with xr.open_zarr(uri,storage_options={"token":"google_default"},consolidated=False,chunks=None) as ds:
                a=ds[band].sel(latitude=center.y,longitude=center.x%360,method="nearest").squeeze(drop=True)
                value=float(a.values)
            if not np.isfinite(value) or (source=="pardig" and value<0):
                return (t.isoformat(),None,"invalid")
            return (t.isoformat(),value,None)
        except Exception as exc:
            return (t.isoformat(),None,type(exc).__name__)
    with ThreadPoolExecutor(max_workers=4) as ex:
        return list(ex.map(read,times))

def historical_sat(times,center):
    uri="gs://satweave_1/zarr/2016_to_2025/mosaic.zarr"
    out=[]
    with xr.open_zarr(uri,storage_options={"token":"google_default"},consolidated=False,chunks=None) as ds:
        a=ds["mosaic_11200_nm"].sel(latitude=center.y,longitude=center.x%360,method="nearest")
        for t in times:
            try:
                v=float(a.sel(time=np.datetime64(t.replace(tzinfo=None))).values)
                out.append((t.isoformat(),v if np.isfinite(v) else None,None if np.isfinite(v) else "invalid"))
            except Exception as exc:
                out.append((t.isoformat(),None,type(exc).__name__))
    return out

def pardig_gee(start,end,center):
    credentials,_=google.auth.default(scopes=["https://www.googleapis.com/auth/earthengine","https://www.googleapis.com/auth/cloud-platform"])
    credentials.refresh(Request())
    ee.Initialize(credentials=credentials,project=os.environ["GEE_PROJECT_ID"])
    p=ee.Geometry.Point([center.x,center.y])
    c=ee.ImageCollection(PARDIG).filterDate(start.isoformat(),end.isoformat()).select("precipitation")
    # Monthly reductions on native grid, mask invalid negative values.
    # A frame published twice is counted once.
    c=c.distinct("system:time_start").map(lambda im: im.updateMask(im.gte(0)))
    n=c.size().getInfo()
    if not n:
        return 0,0,None
    proj=ee.Image(c.first()).projection()
    result=c.sum().rename("sum").addBands(c.count().rename("count")).reduceRegion(
        reducer=ee.Reducer.first(),geometry=p,crs=proj,maxPixels=100).getInfo()
    return n,int(result.get("count") or 0),result.get("sum")

def run(source,month,territory):
    year,m=map(int,month.split("-"))
    start=datetime(year,m,1,tzinfo=UTC)
    today=datetime.now(UTC).replace(hour=0,minute=0,second=0,microsecond=0)
    end=min(start+timedelta(days=calendar.monthrange(year,m)[1]),today)
    if end<=start: raise ValueError("The month has not started")
    places=load_territories()[0]
    territory=territory or next(iter(places))
    place=places[territory]
    center=unary_union(place["polygons"]).centroid
    result={"territory":territory,"geometry_sha256":place["geometry_sha256"],"month":month,"start_utc":start.isoformat(),"end_exclusive_utc":end.isoformat(),
        "partial_month":end.day!=1,"source":source,"native_resolution_degrees":0.1,
        "sampling":"nearest native cell to polygon centroid; regional, not farm-scale","license":LICENSE}
    rows=[]
    if source=="satweave":
        times=frame_times(start,end,360)
        rows=historical_sat(times,center) if year==2025 else read_frames(source,times,center)
        vals=np.array([v for _,v,_ in rows if v is not None])
        result.update(expected=len(times),valid=len(vals),sampling_interval_hours=6,
            mean_brightness_c=float(vals.mean()-273.15) if len(vals) else None,
            cold_ir_threshold_k=COLD_K,
            cold_ir_frequency_pct=float((vals<COLD_K).mean()*100) if len(vals) else None,
            cloud_cover_pct=None,method="Four fixed UTC samples/day; cold IR frequency is not actual cloud cover")
    else:
        times=frame_times(start,end,15)
        if year<2026:  # The open archive starts in 2026; the Earth Engine copy needs an access request.
            n,valid,total=pardig_gee(start,end,center)
            result.update(collection_frames=n,method="GEE native cell sum of 15-minute rates")
            observed_mm=float(total)*250 if total is not None and valid else None
        else:
            rows=read_frames(source,times,center)
            vals=[v for _,v,_ in rows if v is not None]
            valid=len(vals)
            observed_mm=float(sum(vals)*250) if valid else None
            result.update(method="GCS native cell sum of 15-minute rates")
        result.update(expected=len(times),valid=valid,observed_mm=observed_mm,
            accumulated_mm=observed_mm if valid==len(times) else None,
            accumulation_note="rate m/h x 1000 x 0.25h; missing frames not treated as zero")
    result["coverage_pct"]=round(100*result["valid"]/result["expected"],3)
    out=Path("weather-monthly");out.mkdir(exist_ok=True)
    (out/f"{source}-{month}.json").write_text(json.dumps(result,indent=2))
    if rows:
        (out/f"{source}-{month}-frames.json").write_text(json.dumps(rows))
    print("MONTHLY_RESULT",json.dumps(result),flush=True)

if __name__=="__main__":
    run(*sys.argv[1:])
