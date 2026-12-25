"""Read-only Earth Engine image collection search. No environmental formulas."""
import argparse
import json
import math
import os
import re
from datetime import date, timedelta, datetime, timezone

def validate(dataset, bounds, start, end, limit=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+", dataset) or dataset.startswith(("users/", "projects/")) or any(p in (".", "..") for p in dataset.split("/")):
        raise ValueError("Use a public catalog collection ID")
    if len(bounds) != 4 or not all(math.isfinite(x) for x in bounds):
        raise ValueError("Four finite coordinates required")
    w,s,e,n = bounds
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90 and e-w < 180):
        raise ValueError("Invalid bounds; antimeridian crossing not supported")
    a,b = date.fromisoformat(start),date.fromisoformat(end)
    if a > b:
        raise ValueError("Invalid date order")
    if limit is not None and (not isinstance(limit,int) or limit < 1):
        raise ValueError("Explicit limit must be positive")
    return a.isoformat(),(b+timedelta(days=1)).isoformat()

def initialize(project):
    import ee
    import google.auth
    from google.auth.transport.requests import Request
    if not project:
        raise ValueError("Set GEE_PROJECT_ID on the server")
    credentials,_ = google.auth.default(scopes=["https://www.googleapis.com/auth/earthengine","https://www.googleapis.com/auth/cloud-platform"])
    credentials.refresh(Request())
    ee.Initialize(credentials=credentials, project=project)
    return ee

def search(ee, dataset, bounds, start, end, limit=None):
    first,last = validate(dataset,bounds,start,end,limit)
    region = ee.Geometry.Rectangle(list(bounds), proj="EPSG:4326", geodesic=False)
    collection = ee.ImageCollection(dataset).filterBounds(region).filterDate(first,last)
    total = collection.size().getInfo()
    observations = []
    if total:
        ordered = collection.sort("system:time_start",False)
        if limit is not None and limit <= 100:
            items = ordered.limit(limit).getInfo().get("features",[])
        else:
            count = total if limit is None else min(total,limit)
            items = (item for offset in range(0,count,100) for item in ordered.toList(min(100,count-offset),offset).getInfo())
        for item in items:
            p = item.get("properties",{})
            stamp = p.get("system:time_start")
            observations.append({"id":item.get("id") or p.get("system:index"),
                 "date_utc":datetime.fromtimestamp(stamp/1000,timezone.utc).isoformat() if stamp is not None else None,
                 "bands":[b.get("id") for b in item.get("bands",[])],
                 "cloud_scene_pct":p.get("CLOUDY_PIXEL_PERCENTAGE",p.get("CLOUD_COVER"))})
    return {"dataset":dataset,"bounds_wgs84":list(bounds),"start_inclusive":first,"end_exclusive":last,
            "total":total,"returned":len(observations),"truncated":total>len(observations),
            "observations":observations,
            "note":"Footprint intersection only. Does not establish valid pixels, crop coverage or parcel-level clouds."}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--dataset",required=True)
    p.add_argument("--bounds",nargs=4,type=float,required=True)
    p.add_argument("--start",required=True)
    p.add_argument("--end",required=True)
    p.add_argument("--limit",type=int,default=None)
    args=p.parse_args()
    validate(args.dataset,args.bounds,args.start,args.end,args.limit)
    result=search(initialize(os.environ.get("GEE_PROJECT_ID")),args.dataset,args.bounds,args.start,args.end,args.limit)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
