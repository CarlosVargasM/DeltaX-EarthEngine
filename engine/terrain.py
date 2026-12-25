"""Bounded elevation surface and sparse GEDI observations via Earth Engine."""
from engine.query import validate
import math

DEM="USGS/SRTMGL1_003"
GEDI="LARSE/GEDI/GEDI02_A_002_MONTHLY"

def grid(bounds, n=25):
    validate("PUBLIC/IMAGE",bounds,"2026-01-01","2026-01-01")
    w,s,e,north=bounds
    if not isinstance(n,int) or n<1:
        raise ValueError("Grid size must be positive")
    x=[w+(i+0.5)*(e-w)/n for i in range(n)]
    y=[s+(j+0.5)*(north-s)/n for j in range(n)]
    return x,y

def terrain(ee,bounds,n=25):
    x,y=grid(bounds,n)
    points=ee.FeatureCollection([ee.Feature(ee.Geometry.Point([lon,lat]),{"i":i,"j":j}) for j,lat in enumerate(y) for i,lon in enumerate(x)])
    dem=ee.Image(DEM).select("elevation")
    features=dem.sampleRegions(collection=points,properties=["i","j"],scale=30,geometries=False).getInfo().get("features",[])
    z=[[None]*n for _ in range(n)]
    for f in features:
        p=f["properties"]
        z[p["j"]][p["i"]]=p.get("elevation")
    return {"dataset":DEM,"source_year":2000,"lon":x,"lat":y,"z_m":z,"valid":sum(v is not None for row in z for v in row),"total":n*n}

def lidar(ee,bounds,start,end,limit=None):
    a,b=validate(GEDI,bounds,start,end,limit)
    region=ee.Geometry.Rectangle(list(bounds),proj="EPSG:4326",geodesic=False)
    c=ee.ImageCollection(GEDI).filterBounds(region).filterDate(a,b).sort("system:time_start")
    total=c.size().getInfo()
    scenes=[]
    points=[]
    for offset in range(0,total,100):
        batch=c.toList(min(100,total-offset),offset)
        for i in range(min(100,total-offset)):
            raw=ee.Image(batch.get(i))
            scene=raw.get("system:index").getInfo()
            scenes.append(scene)
            height=raw.select("rh98").updateMask(raw.select("quality_flag").eq(1)).updateMask(raw.select("degrade_flag").eq(0))
            height=height.updateMask(height.gte(0))
            kwargs=dict(region=region,projection=height.projection(),dropNulls=True,geometries=True,tileScale=4)
            if limit is not None:
                kwargs.update(numPixels=limit,seed=42)
            samples=height.sample(**kwargs)
            if limit is not None:
                samples=samples.limit(limit)
            count=samples.size().getInfo()
            for pos in range(0,count,1000):
                for f in samples.toList(min(1000,count-pos),pos).getInfo():
                    x,y=f["geometry"]["coordinates"]
                    points.append({"lon":x,"lat":y,"rh98_m":f["properties"]["rh98"],"scene":scene})
    return {"dataset":GEDI,"scene":", ".join(scenes) or None,"scenes":scenes,"points":points,"note":"All available monthly rasters in selected period; native valid raster cells, no interpolation. Explicit sampling only when requested."}
