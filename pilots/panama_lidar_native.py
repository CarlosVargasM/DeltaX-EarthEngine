"""Central Panama native LiDAR SQL adapter. Reuse pinned MRV CMR/download helpers.
No acquisition on import; no invented values, interpolation or quality-based exclusion.
"""
import argparse, hashlib, json, math, os, re, sqlite3, sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import h5py
import numpy as np
from shapely import intersects_xy
from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union

IDS={"PA-PNM-01","PA-ANCON-01","PA-BIOMUSEO-01"}
PRODUCTS={"ATL08_V7":{"short_name":"ATL08","version":"007"}}
SCHEMA="""
CREATE TABLE IF NOT EXISTS scope(id TEXT PRIMARY KEY, geometry TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS granule(product TEXT,id TEXT,start TEXT,end TEXT,status TEXT NOT NULL,detail TEXT,PRIMARY KEY(product,id));
CREATE TABLE IF NOT EXISTS source_file(product TEXT,granule TEXT,file TEXT,sha256 TEXT,bytes INTEGER,metadata TEXT,PRIMARY KEY(product,granule,file));
CREATE TABLE IF NOT EXISTS native_field(product TEXT,granule TEXT,file TEXT,beam TEXT,path TEXT,dtype TEXT,shape TEXT,attributes TEXT,PRIMARY KEY(product,granule,file,beam,path));
CREATE TABLE IF NOT EXISTS sample(product TEXT,granule TEXT,file TEXT,beam TEXT,native_index INTEGER,subindex INTEGER,territory TEXT,lat REAL,lon REAL,delta_time REAL,payload TEXT NOT NULL,PRIMARY KEY(product,granule,file,beam,native_index,subindex,territory));
CREATE TABLE IF NOT EXISTS search_window(product TEXT,start TEXT,end TEXT,candidates INTEGER,status TEXT NOT NULL,PRIMARY KEY(product,start,end));
CREATE INDEX IF NOT EXISTS sample_territory ON sample(territory,product);
"""
def native(v):
    if isinstance(v,np.ndarray):return native(v.tolist())
    if isinstance(v,np.generic):return native(v.item())
    if isinstance(v,(list,tuple)):return [native(x) for x in v]
    if isinstance(v,bytes):return v.decode("utf-8",errors="replace")
    if isinstance(v,int) and abs(v)>9007199254740991:return str(v)
    if isinstance(v,float) and not math.isfinite(v):return None
    if isinstance(v,(str,int,float,bool)) or v is None:return v
    return str(v)
def encoded(v):return json.dumps(v,ensure_ascii=False,allow_nan=False,separators=(",",":"))
def attrs(ds):return {str(k):native(v) for k,v in ds.attrs.items() if k not in ("DIMENSION_LIST","REFERENCE_LIST")}
def digest(path):
    with open(path,"rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def scope(path):
    raw=Path(path).read_bytes(); grouped=defaultdict(list)
    for f in json.loads(raw)["features"]:
        grouped[f["properties"]["territory_id_proposed"]].append(shape(f["geometry"]))
    if set(grouped)!=IDS:raise ValueError("Unexpected Panama scope")
    geoms={k:unary_union(v) for k,v in grouped.items()}
    if any(not g.is_valid or g.is_empty for g in geoms.values()):raise ValueError("Invalid scope")
    return geoms,hashlib.sha256(raw).hexdigest()
def open_db(path,geoms,sha):
    """Open the SQL for the current master. A territory that is new, changed or gone makes the granules pending again."""
    db=sqlite3.connect(path);db.executescript(SCHEMA)
    wanted={k:encoded(mapping(g)) for k,g in geoms.items()}
    stored=dict(db.execute("SELECT id,geometry FROM scope"))
    if stored and stored!=wanted:
        changed=[k for k in stored.keys()|wanted.keys() if stored.get(k)!=wanted.get(k)]
        db.executemany("DELETE FROM sample WHERE territory=?",[(k,) for k in changed])
        db.executemany("DELETE FROM scope WHERE id=?",[(k,) for k in changed])
        db.execute("UPDATE granule SET status='pending'")
        db.execute("DELETE FROM search_window")
        print(json.dumps({"scope_changed":sorted(changed)}),flush=True)
    db.executemany("INSERT INTO scope VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET snapshot_sha256=excluded.snapshot_sha256",[(k,g,sha) for k,g in wanted.items()])
    db.commit()
    if db.execute("PRAGMA integrity_check").fetchone()!=("ok",):raise ValueError("Prior SQL integrity error")
    return db
def pick(group,*names):
    for n in names:
        if n in group and isinstance(group[n],h5py.Dataset):return group[n]
    raise ValueError("Missing required coordinate fields "+str(names))
def extract(db,path,product,gr,geoms,window=None):
    if product not in PRODUCTS:raise ValueError("Disabled or unsupported product")
    gid=gr["id"]; filename=path.name; total=0; union=unary_union(list(geoms.values()))
    with h5py.File(path,"r") as h:
        meta={"root_attributes":attrs(h)}
        if "ancillary_data/atlas_sdp_gps_epoch" in h:meta["atlas_sdp_gps_epoch"]=native(h["ancillary_data/atlas_sdp_gps_epoch"][()])
        db.execute("INSERT OR IGNORE INTO source_file VALUES(?,?,?,?,?,?)",(product,gid,filename,digest(path),path.stat().st_size,encoded(meta)))
        beams=[b for b in h if re.fullmatch(r"gt[123][lr]",b)]
        if not beams:raise ValueError("No native beams")
        for beam in beams:
            group=h[beam]["land_segments"]
            latds,londs=pick(group,"latitude"),pick(group,"longitude")
            lat,lon=np.asarray(latds[:]),np.asarray(londs[:]); n=len(lat)
            if lat.ndim!=1 or lat.shape!=lon.shape:raise ValueError("Coordinate shape mismatch")
            fields={}
            def visit(name,ds):
                if isinstance(ds,h5py.Dataset) and ds.ndim>=1 and ds.shape[0]==n and ds.dtype.kind in "biuf":
                    fields[name]=ds
            group.visititems(visit)
            for name,ds in fields.items():
                db.execute("INSERT OR IGNORE INTO native_field VALUES(?,?,?,?,?,?,?,?)",(product,gid,filename,beam,name,str(ds.dtype),encoded(list(ds.shape)),encoded(attrs(ds))))
            ok=np.isfinite(lat)&np.isfinite(lon)&(abs(lat)<=90)&(abs(lon)<=180)
            ii=np.flatnonzero(ok);ii=ii[intersects_xy(union,lon[ii],lat[ii])]
            def save(i,sub,y,x,payload):
                nonlocal total
                dt=payload.get("delta_time",payload.get("parent_delta_time"))
                if window is not None:
                    if not isinstance(dt,(int,float)) or not math.isfinite(dt):
                        raise ValueError("Missing native observation time")
                    if product=="ATL08_V7":
                        epoch=np.asarray(h["ancillary_data/atlas_sdp_gps_epoch"][()]).reshape(-1)
                        if len(epoch)!=1 or float(epoch[0])!=1198800018.0:raise ValueError("Unexpected ATL08 epoch")
                    # Both declared mission epochs are 2018-01-01 UTC. No leap seconds since then as of the authorized 2026 window.
                    if not window[0]<=dt<window[1]:return
                if not isinstance(dt,(int,float)):dt=None
                for tid,g in geoms.items():
                    if not g.covers(Point(float(x),float(y))):continue
                    db.execute("INSERT OR IGNORE INTO sample VALUES(?,?,?,?,?,?,?,?,?,?,?)",(product,gid,filename,beam,int(i),int(sub),tid,float(y),float(x),dt,encoded(payload)))
                    total+=1
            for i in ii:
                i=int(i);save(i,-1,lat[i],lon[i],{name:native(ds[i]) for name,ds in fields.items()})
            if product=="ATL08_V7":
                # Read native 20m geosegments separately, including when 100m parent is outside.
                from parameters import load
                cfg={r["parameter"]:r["value"] for r in load()["atl08_read_parameters"]}
                names=[cfg[k] for k in ("latitude_field","longitude_field","height_field","canopy_flag_field","terrain_flag_field")]
                arrays={}
                for name in names:
                    ds=pick(group,name); a=ds[:]
                    if a.shape==(5,n) and n!=5:a=a.T
                    if a.shape!=(n,5):raise ValueError("Unexpected 20m matrix "+name)
                    arrays[name]=a
                    db.execute("INSERT OR IGNORE INTO native_field VALUES(?,?,?,?,?,?,?,?)",(product,gid,filename,beam,name,str(ds.dtype),encoded(list(ds.shape)),encoded(attrs(ds))))
                yy,xx=arrays[names[0]],arrays[names[1]]
                i,j=np.where(np.isfinite(yy)&np.isfinite(xx)&(abs(yy)<=90)&(abs(xx)<=180))
                inside=intersects_xy(union,xx[i,j],yy[i,j])
                parents=[k for k in cfg["parent_fields"].split(",") if k in fields]
                for a,b in zip(i[inside],j[inside]):
                    a,b=int(a),int(b)
                    data={name:native(v[a,b]) for name,v in arrays.items()}
                    data.update({"parent/"+name:native(fields[name][a]) for name in parents})
                    if "delta_time" in fields:data["parent_delta_time"]=native(fields["delta_time"][a])
                    save(a,b+1,yy[a,b],xx[a,b],data)
    return total
def run(a):
    sys.path.insert(0,str(Path(a.mrv_engine).resolve()))
    from lidar import discover,PRODUCTS as MRV_PRODUCTS
    from lidar_storage import download_originals
    import earthaccess
    MRV_PRODUCTS.clear();MRV_PRODUCTS.update(PRODUCTS)
    if date.fromisoformat(a.start)>date.fromisoformat(a.end):raise ValueError("Reversed dates")
    window=None
    if a.clip_window:
        epoch=date(2018,1,1)
        window=((date.fromisoformat(a.start)-epoch).days*86400,(date.fromisoformat(a.end)+timedelta(days=1)-epoch).days*86400)
    geoms,sha=scope(a.scope);db=open_db(a.output,geoms,sha)
    try:
        if os.environ.get("EARTHDATA_TOKEN"):
            os.environ.pop("EARTHDATA_USERNAME",None);os.environ.pop("EARTHDATA_PASSWORD",None)
        if not earthaccess.login(strategy="environment",persist=False).authenticated:raise RuntimeError("Earthdata authentication failed")
        catalog=discover(mapping(unary_union(list(geoms.values()))),a.start,a.end,a.product)
        if catalog["truncated"]:raise RuntimeError("Incomplete catalogue")
        candidates=sorted(catalog["granules"],key=lambda g:g.get("start") or "",reverse=True)
        db.execute("INSERT OR REPLACE INTO search_window VALUES(?,?,?,?,?)",(a.product,a.start,a.end,len(candidates),"in_progress"));db.commit()
        pending=[g for g in candidates if not db.execute("SELECT 1 FROM granule WHERE product=? AND id=? AND status='processed'",(a.product,g["id"])).fetchone()]
        failed=0
        for gr,paths,error in download_originals(pending,Path(a.originals)/a.product,(".nasa.gov",".ornl.gov",".nsidc.org")):
            try:
                if error is not None:raise error
                if not paths:raise ValueError("No HDF5 files")
                for path in paths:
                    if not h5py.is_hdf5(path):raise ValueError("Invalid HDF5")
                    extract(db,path,a.product,gr,geoms,window)
                db.execute("INSERT OR REPLACE INTO granule VALUES(?,?,?,?,?,?)",(a.product,gr["id"],gr["start"],gr["end"],"processed",None));db.commit()
            except Exception as e:
                db.rollback();failed+=1
                db.execute("INSERT OR REPLACE INTO granule VALUES(?,?,?,?,?,?)",(a.product,gr["id"],gr["start"],gr["end"],"error",type(e).__name__));db.commit()
                print("GRANULE_ERROR",gr["id"],type(e).__name__,flush=True)
        status="partial_error" if failed else "complete" if candidates else "no_acquisitions"
        db.execute("UPDATE search_window SET status=? WHERE product=? AND start=? AND end=?",(status,a.product,a.start,a.end));db.commit()
        print("SQL_INTEGRITY",db.execute("PRAGMA integrity_check").fetchone(),flush=True)
        for tid in sorted(geoms):
            print("SAMPLES",tid,a.product,db.execute("SELECT count(*) FROM sample WHERE territory=? AND product=?",(tid,a.product)).fetchone()[0],flush=True)
        if failed or db.execute("PRAGMA integrity_check").fetchone()!=("ok",):raise SystemExit(1)
    finally:db.close()
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--product",required=True,choices=PRODUCTS);p.add_argument("--start",required=True);p.add_argument("--end",required=True)
    p.add_argument("--scope",default="pilots/panama_nov2026.geojson");p.add_argument("--output",required=True);p.add_argument("--mrv-engine",required=True)
    p.add_argument("--clip-window",action="store_true",help="Exclude native centers outside authorized UTC dates");p.add_argument("--originals",default=os.environ.get("DELTAX_LIDAR_ORIGINALS","lidar-originals"))
    run(p.parse_args())
