"""Read-only publication of nonsensitive native terrain of three public Panama parks and scene metadata."""
import json,sqlite3,hashlib,math
from pathlib import Path
from datetime import datetime,timezone
from shapely.geometry import shape,Point
from affine import Affine
allowed={"PA-PNM-01","PA-ANCON-01","PA-BIOMUSEO-01"}
outdir=Path("data");outdir.mkdir(exist_ok=True)
def open_db(path):
    c=sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)
    assert c.execute("pragma quick_check").fetchone()==("ok",)
    return c
with open_db("archive/dem/panama-dem_copernicus.sqlite") as c:
    territories={k:json.loads(g) for k,g in c.execute("select id,geometry from territory") if k in allowed}
    assert set(territories)==allowed
    grids={k:{"crs":crs,"transform":json.loads(tr)} for k,crs,tr in c.execute("select id,crs,transform from grid")}
    assert all(g["crs"]=="EPSG:4326" for g in grids.values())
    records=[]
    for tid,asset,g,col,row,val,valid in c.execute("""select o.territory,o.asset,o.grid,o.col,o.row,o.value,o.valid from observation o join progress p
      on p.territory=o.territory and p.source=o.source and p.asset=o.asset and p.band=o.band where o.source='dem_copernicus' and o.band='DEM' and p.status='done' order by o.territory,o.asset,o.row,o.col"""):
        if tid not in allowed:continue
        records.append([tid,asset,g,col,row,val,valid])
    assert records
    (outdir/"dem.json").write_text(json.dumps({"source":"DeltaX-EarthEngine","product":"COPERNICUS/DEM/GLO30","archive_artifact":16797143859,"territories":territories,"grids":grids,"fields":["territory","asset","grid","col","row","value","valid"],"records":records},separators=(",",":"),allow_nan=False))
    print("DEM",len(records),sum(r[-1] for r in records))
with open_db("archive/s2/panama-s2_l2.sqlite") as c:
    features=[]
    for asset,stamp,metadata in c.execute("select asset,stamp,metadata from acquisition where source='s2_l2'"):
        p=json.loads(metadata);fp=p.get("system:footprint")
        if not fp:continue
        if fp["type"]=="LinearRing":fp={"type":"Polygon","coordinates":[fp["coordinates"]]}
        covered=[k for k,n in c.execute("select territory,count(*) from observation where source='s2_l2' and asset=? and valid=1 group by territory",(asset,)) if k in allowed and n]
        if not covered:continue
        features.append({"type":"Feature","id":asset,"collection":"sentinel-2-l2a","geometry":fp,"properties":{"datetime":datetime.fromtimestamp(float(stamp)/1000,timezone.utc).isoformat(),"platform":p.get("SPACECRAFT_NAME"),"eo:cloud_cover":p.get("CLOUDY_PIXEL_PERCENTAGE"),"stored_territories":covered},"assets":{},"links":[]})
    assert features
    (outdir/"scenes.json").write_text(json.dumps({"source":"DeltaX-EarthEngine","type":"FeatureCollection","scope":"scene metadata of stored public Panama park observations only","archive_artifact":16796524753,"features":features},separators=(",",":"),allow_nan=False))
    print("SCENES",len(features))
(outdir/"availability.json").write_text(json.dumps({"source":"DeltaX-EarthEngine","chirps3_rnl":{"status":"not_available","reason":"exact original archive not verified"},"nasa_power_solar":{"status":"not_available","reason":"exact original archive not verified"}},indent=2))
