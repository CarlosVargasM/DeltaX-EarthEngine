"""Private, read-only service for already recovered native Earth Engine SQL data."""
import json,os,sqlite3,math
from contextlib import closing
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

class SceneSearch(BaseModel):
    collections:list[str]
    datetime:str
    intersects:dict|None=None
    bbox:list[float]|None=None
    limit:int|None=None

@app.post("/api/satellite/search")
def scene_search(req:SceneSearch):
    from datetime import datetime,timezone
    from shapely.geometry import box,Polygon
    requested={c.casefold() for c in req.collections}
    if not requested:raise HTTPException(400,"Specify collections or *")
    try:
        start,end=[datetime.fromisoformat(x.replace("Z","+00:00")).timestamp()*1000 for x in req.datetime.split("/")]
        area=shape(req.intersects) if req.intersects else box(*req.bbox)
        if start>end or not area.is_valid or area.is_empty:raise ValueError()
    except Exception:raise HTTPException(400,"Invalid geographic or temporal scope")
    out=[]
    for path in archive_paths():
        try:
            with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                territories={k:shape(json.loads(g)) for k,g in db.execute("SELECT id,geometry FROM territory")}
                selected={k for k,g in territories.items() if g.intersects(area)}
                for source,asset,stamp,collection,meta in db.execute("SELECT source,asset,stamp,collection,metadata FROM acquisition WHERE CAST(stamp AS REAL) BETWEEN ? AND ?",(start,end)):
                    names={source.casefold(),str(collection or "").casefold()}
                    if source=="s2_l2":names.add("sentinel-2-l2a")
                    if "*" not in requested and not names.intersection(requested):continue
                    p=json.loads(meta or "{}");fp=p.get("system:footprint")
                    if fp and fp.get("type")=="LinearRing":fp={"type":"Polygon","coordinates":[fp["coordinates"]]}
                    if fp and not area.intersects(shape(fp)):continue
                    covered=[{"territory":tid,"valid_values":n} for tid,n in db.execute("SELECT territory,count(*) FROM observation WHERE source=? AND asset=? AND valid=1 GROUP BY territory",(source,asset)) if tid in selected and n]
                    if not covered:continue
                    props={"datetime":datetime.fromtimestamp(float(stamp)/1000,timezone.utc).isoformat(),
                           "platform":p.get("SPACECRAFT_NAME") or p.get("SPACECRAFT_ID"),"eo:cloud_cover":p.get("CLOUDY_PIXEL_PERCENTAGE",p.get("CLOUD_COVER")),"archive_source":"DeltaX-EarthEngine","stored_territories":covered,"archive_asset":asset,"native_collection":collection,"native_source":source}
                    out.append({"type":"Feature","id":asset,"collection":"sentinel-2-l2a" if source=="s2_l2" else collection or source,"geometry":fp,"properties":props,"assets":{},"links":[]})
        except sqlite3.Error as e:raise HTTPException(503,"EarthEngine archive schema unavailable") from e
    return {"type":"FeatureCollection","features":sorted(out,key=lambda x:x["properties"]["datetime"]),"numberMatched":len(out),"links":[],"source":"DeltaX-EarthEngine","scope":"stored acquisitions only"}

def archive_paths():
    paths=[]
    for key in ("DELTAX_EE_S2_SQL","DELTAX_EE_DEM_SQL"):
        if os.environ.get(key):paths.append(Path(os.environ[key]))
    if os.environ.get("DELTAX_EE_SQL_DIR"):paths.extend(Path(os.environ["DELTAX_EE_SQL_DIR"]).glob("*.sqlite"))
    paths.extend((Path(__file__).resolve().parent/"data").glob("*.sqlite"))
    paths=sorted({p.resolve() for p in paths if p.is_file()})
    if not paths:raise HTTPException(503,"EarthEngine numeric SQL archives not mounted")
    return paths

@app.get("/api/satellite/collections")
def collections():
    result=set()
    for path in archive_paths():
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            result.update((source,collection or source) for source,collection in db.execute("SELECT DISTINCT source,collection FROM acquisition"))
    return {"collections":[{"source":s,"collection":c} for s,c in sorted(result)]}

class PowerSolarRequest(BaseModel):
    temporal:str
    scope:str
    parameters:dict[str,str]

@app.post("/api/satellite/nasa-power-solar")
def power_solar(req:PowerSolarRequest):
    """Read an exact previously archived NASA POWER solar response, never acquire one."""
    import hashlib
    from urllib.parse import urlencode
    if req.temporal not in ("daily","monthly") or req.scope not in ("point","regional"):
        raise HTTPException(400,"Invalid NASA POWER solar query")
    p=req.parameters
    if p.get("parameters")!="ALLSKY_SFC_SW_DWN" or p.get("format","").lower()!="json":
        raise HTTPException(400,"Only the authorized solar product is accepted")
    allowed={"parameters","community","start","end","format","latitude","longitude","latitude-min","latitude-max","longitude-min","longitude-max"}
    if set(p)-allowed:raise HTTPException(400,"Unexpected solar query parameter")
    configured=os.environ.get("DELTAX_EE_POWER_SOLAR_DIR")
    if not configured:raise HTTPException(503,"Exact NASA POWER solar archive not mounted")
    key=hashlib.sha256(json.dumps([req.temporal,req.scope,sorted(p.items())],separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
    path=Path(configured)/(key+".json")
    if not path.is_file():raise HTTPException(404,"Exact archived solar response not available")
    try:original=json.loads(path.read_text())
    except (OSError,ValueError) as e:raise HTTPException(503,"Archived solar response unreadable") from e
    return {"archive_source":"DeltaX-EarthEngine","original_source":"NASA POWER solar","archive_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"payload":original}

@app.get("/api/satellite/observations")
def observations(territory:str,source:str,band:str|None=None):
    """Stream all native cell records for a stored territory and product, retaining validity masks."""
    from fastapi.responses import StreamingResponse
    mounts={"s2_l2":"DELTAX_EE_S2_SQL","dem_copernicus":"DELTAX_EE_DEM_SQL"}
    configured=os.environ.get(mounts.get(source,"")) if source in mounts else None
    # Additional original SQL partitions may be mounted by product in a private archive directory.
    candidates=[Path(configured)] if configured else []
    root=os.environ.get("DELTAX_EE_SQL_DIR")
    if source.replace("_","").isalnum():
        for directory in ([Path(root)] if root else [])+[Path(__file__).resolve().parent/"data"]:
            candidates.extend(sorted(directory.glob("*-"+source+".sqlite")))
    configured=None
    for candidate in dict.fromkeys(candidates):
        if not candidate.is_file():continue
        try:
            with closing(sqlite3.connect(candidate.resolve().as_uri()+"?mode=ro",uri=True)) as probe:
                # A partition whose acquisition failed keeps its territories without any observation.
                if probe.execute("SELECT 1 FROM observation WHERE territory=? AND source=? LIMIT 1",(territory,source)).fetchone():
                    configured=str(candidate)
                    break
        except sqlite3.Error as e:
            raise HTTPException(503,"EarthEngine archive schema unavailable") from e
    if not configured:
        if any(p.is_file() for p in candidates):raise HTTPException(404,"No stored observations of this product for the territory")
        raise HTTPException(503,"Requested native SQL archive not mounted")
    db=sqlite3.connect(Path(configured).resolve().as_uri()+"?mode=ro",uri=True,check_same_thread=False)
    db.row_factory=sqlite3.Row
    try:
        if not db.execute("SELECT 1 FROM territory WHERE id=?",(territory,)).fetchone():
            raise HTTPException(404,"Territory absent from EarthEngine archive")
        sql="""SELECT o.*,g.crs,g.transform,a.stamp,a.collection,v.dtype
        FROM observation o JOIN grid g ON g.id=o.grid JOIN acquisition a ON a.source=o.source AND a.asset=o.asset
        JOIN variable v ON v.source=o.source AND v.asset=o.asset AND v.band=o.band AND v.grid=o.grid
        WHERE o.territory=? AND o.source=?"""
        args=[territory,source]
        if band is not None:sql+=" AND o.band=?";args.append(band)
        sql+=" ORDER BY o.asset,o.band,o.grid,o.row,o.col"
        cursor=db.execute(sql,args)
    except Exception:
        db.close();raise
    def lines():
        try:
            for row in cursor:
                yield json.dumps({**dict(row),"archive_source":"DeltaX-EarthEngine"},allow_nan=False)+"\n"
        finally:db.close()
    return StreamingResponse(lines(),media_type="application/x-ndjson")

@app.get("/api/satellite/lidar")
def lidar_observations(territory:str,product:str):
    """Stream original numerical HDF5 records already stored centrally; no network acquisition."""
    from fastapi.responses import StreamingResponse
    products={"ATL08_V7","ATL03","GEDI02_A","GEDI02_B","GEDI04_A"}
    if product not in products:raise HTTPException(400,"Unsupported native LiDAR product")
    root=os.environ.get("DELTAX_EE_LIDAR_SQL_DIR")
    candidates=[]
    if root:
        candidates.extend(sorted(Path(root).glob("*-"+product+".sqlite")))
    archive_type="atl08" if product=="ATL08_V7" else "additional"
    pattern="*-"+product+".sqlite" if product=="ATL08_V7" else "*-additional-lidar.sqlite"
    if root and archive_type=="additional":
        candidates.extend(sorted(Path(root).glob(pattern)))
    permanent=Path(__file__).resolve().parent/"data"/"lidar"/archive_type
    candidates.extend(sorted(permanent.glob(pattern)))
    path=None
    for candidate in dict.fromkeys(candidates):
        if not candidate.is_file():continue
        try:
            with closing(sqlite3.connect(candidate.resolve().as_uri()+"?mode=ro",uri=True)) as probe:
                if probe.execute("SELECT 1 FROM scope WHERE id=?",(territory,)).fetchone():
                    path=candidate
                    break
        except sqlite3.Error as e:
            raise HTTPException(503,"Native LiDAR archive schema unavailable") from e
    if path is None:
        if any(p.is_file() for p in candidates):raise HTTPException(404,"Territory not in native archive")
        raise HTTPException(503,"Native LiDAR SQL archive not mounted")
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,check_same_thread=False)
    db.row_factory=sqlite3.Row
    try:
        if not db.execute("SELECT 1 FROM scope WHERE id=?",(territory,)).fetchone():raise HTTPException(404,"Territory not in native archive")
        cursor=db.execute("""SELECT s.*,g.start AS granule_start,g.end AS granule_end,f.sha256 AS source_sha256
        FROM sample s JOIN granule g ON s.product=g.product AND s.granule=g.id
        JOIN source_file f ON f.product=s.product AND f.granule=s.granule AND f.file=s.file
        WHERE s.product=? AND s.territory=? AND g.status='processed'
        ORDER BY g.start,s.granule,s.beam,s.native_index,s.subindex""",(product,territory))
    except Exception:
        db.close();raise
    def lines():
        try:
            for row in cursor:
                d=dict(row);d["payload"]=json.loads(d["payload"]);d["archive_source"]="DeltaX-EarthEngine";d["original_source"]="NASA Earthdata"
                yield json.dumps(d,allow_nan=False)+"\n"
        finally:db.close()
    return StreamingResponse(lines(),media_type="application/x-ndjson")
