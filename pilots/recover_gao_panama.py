"""GAO Panama 2012 published numeric maps. Keep only the two approved polygons.
No interpolation, resampling, images, or claim of direct LiDAR shots.
"""
import hashlib,json,math,sqlite3,tempfile,zipfile
from pathlib import Path
from urllib.parse import urlsplit
import requests,numpy as np,rasterio
from pyproj import Transformer
from shapely import intersects_xy
from shapely.geometry import shape,box
from shapely.ops import unary_union
from rasterio.windows import Window,from_bounds
IDS={"PA-ANCON-01","PA-BIOMUSEO-01"}
RECORD="4624240"
def dump(v):return json.dumps(v,default=str,ensure_ascii=False,allow_nan=False)
def download(url,path,checksum):
    if urlsplit(url).hostname!="zenodo.org":raise ValueError("Unexpected source host")
    algorithm,expected=checksum.split(":",1);h=hashlib.new(algorithm)
    with requests.get(url,stream=True,timeout=(30,180)) as r:
        r.raise_for_status()
        with path.open("wb") as f:
            for b in r.iter_content(1024*1024):
                if b:h.update(b);f.write(b)
    if h.hexdigest()!=expected:raise ValueError("Provider checksum mismatch")
    return checksum
def extract(path,db,geoms,source_id,checksum):
    counts={}
    with rasterio.open(path) as src:
        if src.crs is None:raise ValueError("Missing native CRS")
        if any(x in path.name.lower() for x in ("rgb","ortho","photo","thumbnail")):raise ValueError("Non-numeric imagery excluded")
        to_native=Transformer.from_crs(4326,src.crs,always_xy=True)
        to_geo=Transformer.from_crs(src.crs,4326,always_xy=True)
        meta={"crs":src.crs.to_wkt(),"transform":list(src.transform),"dtypes":list(src.dtypes),"shape":[src.count,src.height,src.width],"units":list(src.units),"descriptions":list(src.descriptions),"nodata":[str(x) for x in src.nodatavals],"scales":list(src.scales),"offsets":list(src.offsets),"tags":src.tags(),"date":"2012","kind":"published_lidar_satellite_derived_map_not_direct_lidar"}
        db.execute("insert into source values(?,?,?,?)",(source_id,path.name,checksum,dump(meta)))
        for tid,g in geoms.items():
            n=0;masked=0
            bounds=to_native.transform_bounds(*g.bounds,densify_pts=21)
            if not box(*bounds).intersects(box(*src.bounds)):
                counts[tid]={"valid":0,"masked":0,"status":"outside_raster"};continue
            w=from_bounds(*bounds,transform=src.transform)
            c0=max(0,math.floor(w.col_off));r0=max(0,math.floor(w.row_off))
            c1=min(src.width,math.ceil(w.col_off+w.width));r1=min(src.height,math.ceil(w.row_off+w.height))
            for row in range(r0,r1,256):
                for col in range(c0,c1,256):
                    win=Window(col,row,min(256,c1-col),min(256,r1-row))
                    rr,cc=np.indices((int(win.height),int(win.width)));rr+=row;cc+=col
                    a,b,c,d,e,f=tuple(src.transform)[:6]
                    lon,lat=to_geo.transform(a*(cc+.5)+b*(rr+.5)+c,d*(cc+.5)+e*(rr+.5)+f)
                    ii,jj=np.where(intersects_xy(g,lon,lat))
                    for band in range(1,src.count+1):
                        v=src.read(band,window=win);mask=src.read_masks(band,window=win)
                        ok=(mask[ii,jj]!=0)&np.isfinite(v[ii,jj])
                        db.executemany("insert into cell values(?,?,?,?,?,?,?,?,?)",((source_id,tid,band,int(rr[i,j]),int(cc[i,j]),float(lon[i,j]),float(lat[i,j]),v[i:i+1,j:j+1].tobytes(),float(v[i,j])) for i,j in zip(ii[ok],jj[ok])))
                        n+=int(ok.sum());masked+=int((~ok).sum())
            counts[tid]={"valid":n,"masked":masked,"status":"verified" if n else "no_valid_cells"}
        db.commit()
    return counts
def main():
    raw=Path("pilots/panama_nov2026.geojson").read_bytes()
    geoms={tid:unary_union([shape(f["geometry"]) for f in json.loads(raw)["features"] if f["properties"]["territory_id_proposed"]==tid]) for tid in IDS}
    if any(g.is_empty or not g.is_valid for g in geoms.values()):raise ValueError("Invalid approved geometry")
    out=Path("Panama/GAO-2012");out.mkdir(parents=True,exist_ok=True)
    report={"record":RECORD,"doi":"10.5281/zenodo.4624240","acquisition":"2012","scope_sha256":hashlib.sha256(raw).hexdigest(),"products":{}}
    db=sqlite3.connect(out/"gao-2012.sqlite")
    db.executescript("CREATE TABLE source(id TEXT PRIMARY KEY,name TEXT,checksum TEXT,metadata TEXT); CREATE TABLE cell(source TEXT,territory TEXT,band INTEGER,row INTEGER,col INTEGER,lon REAL,lat REAL,raw BLOB,value REAL,PRIMARY KEY(source,territory,band,row,col));")
    try:
        response=requests.get("https://zenodo.org/api/records/"+RECORD,timeout=60);response.raise_for_status();record=response.json()
        files=record["files"];report["catalogue"]=[{k:x.get(k) for k in ("key","size","checksum")} for x in files]
        print("GAO_CATALOGUE",dump(report["catalogue"]),flush=True)
        if str(record["id"])!=RECORD:raise ValueError("Unexpected catalogue ID")
        for idx,f in enumerate(files):
            key=f["key"];suffix=Path(key).suffix.lower()
            if suffix not in (".tif",".tiff",".zip"):continue
            if any(x in key.lower() for x in ("rgb","ortho","photo","thumbnail")):continue
            with tempfile.TemporaryDirectory() as tmp:
                local=Path(tmp)/Path(key).name
                checksum=download(f["links"]["self"],local,f["checksum"])
                if suffix==".zip":
                    with zipfile.ZipFile(local) as z:
                        for j,m in enumerate(z.infolist()):
                            if Path(m.filename).suffix.lower() not in (".tif",".tiff") or any(x in m.filename.lower() for x in ("rgb","ortho","photo","thumbnail")):continue
                            target=Path(tmp)/str(j)/Path(m.filename).name;target.parent.mkdir()
                            with z.open(m) as a,target.open("wb") as b:
                                import shutil
                                shutil.copyfileobj(a,b)
                            report["products"][m.filename]=extract(target,db,geoms,str(idx)+":"+str(j),checksum)
                else:report["products"][key]=extract(local,db,geoms,str(idx),checksum)
        if not report["products"]:raise ValueError("No readable numeric GeoTIFF products found")
        if db.execute("pragma integrity_check").fetchone()!=("ok",):raise ValueError("SQL integrity error")
        totals={tid:db.execute("select count(*) from cell where territory=?",(tid,)).fetchone()[0] for tid in IDS}
        report["totals"]=totals;report["status"]="verified" if all(totals.values()) else "partial_or_no_coverage"
        print("GAO_RESULT",dump(report),flush=True)
        if not any(totals.values()):raise ValueError("No valid cells")
    except Exception as e:
        report["error"]=str(e);report["status"]="error";print("GAO_ERROR",str(e),flush=True);raise
    finally:
        db.close();(out/"manifest.json").write_text(dump(report))
if __name__=="__main__":main()
