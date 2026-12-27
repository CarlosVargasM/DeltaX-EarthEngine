"""Verify actual archive records via local ASGI requests; no provider access."""
import os,sqlite3,json,asyncio
from pathlib import Path
from shapely.geometry import shape,mapping,Point
from shapely.ops import unary_union
from affine import Affine
from pyproj import Transformer
from httpx import AsyncClient,ASGITransport
from archive_api import app

async def main():
    with sqlite3.connect(Path(os.environ["DELTAX_EE_DEM_SQL"]).resolve().as_uri()+"?mode=ro",uri=True) as db:
        assert db.execute("pragma quick_check").fetchone()==("ok",)
        terr={k:shape(json.loads(g)) for k,g in db.execute("select id,geometry from territory")}
        pts=[];expected=[]
        for k,geom in terr.items():
            for col,row,val,crs,tr in db.execute("""select o.col,o.row,o.value,g.crs,g.transform
            from observation o join grid g on o.grid=g.id join progress p on p.territory=o.territory and p.source=o.source and p.asset=o.asset and p.band=o.band
            where o.territory=? and o.band='DEM' and o.valid=1 and p.status='done'""",(k,)):
                x,y=Affine(*json.loads(tr))*(col+.5,row+.5)
                lon,lat=Transformer.from_crs(crs,"EPSG:4326",always_xy=True).transform(x,y)
                if geom.covers(Point(lon,lat)):
                    pts.append({"lat":lat,"lon":lon});expected.append(val);break
            else:raise AssertionError("No archived native DEM sample for "+k)
    async with AsyncClient(transport=ASGITransport(app=app),base_url="http://archive.local") as h:
        r=await h.post("/api/satellite/elevation",json={"points":pts+[{"lat":0,"lon":0}]})
        r.raise_for_status()
        assert r.json()["elevation"]==expected+[None],r.json()
        print("Native DEM read verified",list(terr),expected)
        r=await h.post("/api/satellite/search",json={"collections":["sentinel-2-l2a"],
            "datetime":"2026-11-01T00:00:00Z/2026-11-30T23:59:59Z","intersects":mapping(unary_union(list(terr.values())))})
        r.raise_for_status()
        assert r.json()["numberMatched"]==2,r.json()
        assert all(not f["assets"] for f in r.json()["features"])
        print("Native Sentinel-2 scene records verified",r.json()["numberMatched"])
        r=await h.get("/api/satellite/collections")
        r.raise_for_status()
        assert {"s2_l2","dem_copernicus"}<={c["source"] for c in r.json()["collections"]},r.json()
        if not os.environ.get("DELTAX_EE_CHIRPS3_RNL_DIR"):
            r=await h.get("/api/satellite/chirps3-rnl",params={"day":"2026-11-01","lat":9,"lon":-79})
            assert r.status_code==503
            print("Missing CHIRPS3 archive produces explicit 503, not fallback")
if __name__=="__main__":asyncio.run(main())
