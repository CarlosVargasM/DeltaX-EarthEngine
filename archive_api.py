"""Private, read-only service for already recovered native Earth Engine SQL data."""
import json,os,sqlite3,math
from pathlib import Path
from fastapi import FastAPI,HTTPException
from pydantic import BaseModel
from affine import Affine
from pyproj import Transformer
from shapely.geometry import shape,Point

app=FastAPI(title="DeltaX EarthEngine archive (private)")
class Position(BaseModel):
    lat:float
    lon:float
class ElevationRequest(BaseModel):
    points:list[Position]

@app.post("/api/satellite/elevation")
def elevation(req:ElevationRequest):
    configured=os.environ.get("DELTAX_EE_DEM_SQL")
    if not configured or not Path(configured).is_file():
        raise HTTPException(503,"EarthEngine native DEM SQL archive is not mounted")
    db=sqlite3.connect(Path(configured).resolve().as_uri()+"?mode=ro",uri=True)
    try:
        geoms={tid:shape(json.loads(g)) for tid,g in db.execute("SELECT id,geometry FROM territory")}
        grids=[]
        for source,asset,band,gridid,crs,tr in db.execute("""SELECT DISTINCT v.source,v.asset,v.band,v.grid,g.crs,g.transform
            FROM variable v JOIN grid g ON g.id=v.grid
            WHERE v.source IN ('dem_copernicus','dem_srtm','dem_nasa','dem_alos') AND lower(v.band) IN ('dem','elevation','ave') ORDER BY v.source,v.asset"""):
            grids.append((source,asset,band,gridid,Transformer.from_crs("EPSG:4326",crs,always_xy=True),~Affine(*json.loads(tr))))
        out=[];provenance=[]
        for pt in req.points:
            if not math.isfinite(pt.lat) or not math.isfinite(pt.lon) or abs(pt.lat)>90 or abs(pt.lon)>180:
                raise HTTPException(400,"Invalid coordinates")
            tids=[tid for tid,g in geoms.items() if g.covers(Point(pt.lon,pt.lat))]
            value=None;record=None
            for tid in tids:
                for source,asset,band,gridid,project,inverse in grids:
                    x,y=project.transform(pt.lon,pt.lat);col,row=map(math.floor,inverse*(x,y))
                    found=db.execute("""SELECT o.value FROM observation o JOIN progress p
                    ON p.territory=o.territory AND p.source=o.source AND p.asset=o.asset AND p.band=o.band
                    WHERE o.territory=? AND o.source=? AND o.asset=? AND o.band=? AND o.grid=? AND o.col=? AND o.row=? AND o.valid=1 AND p.status='done'""",(tid,source,asset,band,gridid,col,row)).fetchone()
                    if found and found[0] is not None:
                        value=found[0];record={"territory":tid,"source":source,"asset":asset,"band":band,"grid":gridid,"col":col,"row":row};break
                if record:break
            out.append(value);provenance.append(record)
        return {"source":"DeltaX-EarthEngine","elevation":out,"native_cells":provenance,"method":"read stored native cell; no interpolation or external acquisition"}
    except sqlite3.Error as e:raise HTTPException(503,"EarthEngine archive schema unavailable") from e
    finally:db.close()

@app.get("/api/satellite/chirps3-rnl")
def chirps3_rnl(day:str,lon:float,lat:float):
    """Read the exact WFP CHIRPS3 RNL product from the centrally mounted archive."""
    from datetime import date
    from hashlib import sha256
    try:d=date.fromisoformat(day)
    except ValueError:raise HTTPException(400,"Invalid date")
    if not (math.isfinite(lon) and math.isfinite(lat) and -180<=lon<180 and -60<lat<60):
        raise HTTPException(400,"Outside product coverage")
    configured=os.environ.get("DELTAX_EE_CHIRPS3_RNL_DIR")
    if not configured:raise HTTPException(503,"Exact CHIRPS3 RNL archive is not mounted")
    path=Path(configured)/f"{d:%Y/%m/%d}/chirps-v3.0.rnl.{d:%Y.%m.%d}.tif"
    original=f"https://data.source.coop/wfp/chirps-rnl-daily/v3.0/{d:%Y/%m/%d}/chirps-v3.0.rnl.{d:%Y.%m.%d}.tif"
    out={"archive_source":"DeltaX-EarthEngine","source":"WFP HDC / UCSB CHIRPS3 RNL","doi":"10.15780/G2JQ0P","date":day,"rain_mm":None,
         "resolution_deg":0.05,"asset_url":original,"status":"unavailable","location_method":"native_pixel_point","release_status":"not_verified"}
    if not path.is_file():return out
    import rasterio
    with rasterio.open(path) as ds:
        x,y=Transformer.from_crs("EPSG:4326",ds.crs,always_xy=True).transform(lon,lat)
        if not (ds.bounds.left<=x<ds.bounds.right and ds.bounds.bottom<y<=ds.bounds.top):
            out["status"]="outside_raster";return out
        v=next(ds.sample([(x,y)],masked=True))[0]
        if not getattr(v,"mask",False):
            raw=float(v)
            if math.isfinite(raw):out["raw_value"]=raw
            if math.isfinite(raw) and raw>=0 and raw!=ds.nodata:
                out.update(rain_mm=raw,status="gridded_estimate")
            else:out["status"]="nodata"
        else:out["status"]="nodata"
        row,col=ds.index(x,y);out["native_cell"]=[row,col]
    return out
