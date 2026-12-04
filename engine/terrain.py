"""Bounded elevation surface and sparse GEDI observations via Earth Engine."""
from engine.query import validate
import math

DEM="USGS/SRTMGL1_003"
GEDI="LARSE/GEDI/GEDI02_A_002_MONTHLY"

def grid(bounds, n=25):
    validate("PUBLIC/IMAGE",bounds,"2026-01-01","2026-01-01")
    w,s,e,north=bounds
    if e-w>0.2 or north-s>0.2:
        raise ValueError("3D preview supports areas up to 0.2 degrees per side")
    if not isinstance(n,int) or not 8<=n<=40:
        raise ValueError("Grid size must be 8–40")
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

def lidar(ee,bounds,start,end,limit=500):
    grid(bounds)
    a,b=validate(GEDI,bounds,start,end, min(limit,100))
    if not isinstance(limit,int) or not 1<=limit<=1000:
        raise ValueError("GEDI sample limit must be 1–1000")
    region=ee.Geometry.Rectangle(list(bounds),proj="EPSG:4326",geodesic=False)
    c=ee.ImageCollection(GEDI).filterBounds(region).filterDate(a,b).sort("system:time_start",False)
    if not c.size().getInfo():
        return {"dataset":GEDI,"scene":None,"points":[],"note":"No monthly raster in period"}
    # One explicitly identified month, not an inferred continuous canopy.
    raw=ee.Image(c.first())
    scene=raw.get("system:index").getInfo()
    height=raw.select("rh98").updateMask(raw.select("quality_flag").eq(1)).updateMask(raw.select("degrade_flag").eq(0))
    height=height.updateMask(height.gte(0))
    items=height.sample(region=region,scale=25,numPixels=limit,seed=42,dropNulls=True,geometries=True,tileScale=2).limit(limit).getInfo().get("features",[])
    points=[{"lon":f["geometry"]["coordinates"][0],"lat":f["geometry"]["coordinates"][1],"rh98_m":f["properties"]["rh98"]} for f in items]
    return {"dataset":GEDI,"scene":scene,"points":points,"note":"Latest available monthly raster in the selected period; sampled valid raster cells only; no interpolation or extrapolation."}
