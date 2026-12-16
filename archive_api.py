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
