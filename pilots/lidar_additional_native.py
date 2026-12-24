"""Extract native photon/footprint numeric fields from local HDF5 into separate SQL."""
import argparse, json, re, sqlite3
from pathlib import Path
import h5py
import numpy as np
from shapely import intersects_xy
from shapely.ops import unary_union
from panama_lidar_native import open_db, native, encoded, attrs, digest
from territorial_date_download import territories
import hashlib
from shapely.geometry import mapping

LAYOUTS={
    "ATL03":(r"gt[123][lr]","heights","lat_ph","lon_ph"),
    "GEDI02_A":(r"BEAM\d{4}","","lat_lowestmode","lon_lowestmode"),
    "GEDI02_B":(r"BEAM\d{4}","","geolocation/lat_lowestmode","geolocation/lon_lowestmode"),
    "GEDI04_A":(r"BEAM\d{4}","","lat_lowestmode","lon_lowestmode"),
}
def extract(db,path,product,granule,geoms,window):
    pattern,sub,latkey,lonkey=LAYOUTS[product]
    union=unary_union(list(geoms.values()))
    filename=path.name
    with h5py.File(path,"r") as h:
        db.execute("INSERT OR IGNORE INTO source_file VALUES(?,?,?,?,?,?)",(product,granule,filename,digest(path),path.stat().st_size,encoded(attrs(h))))
        beams=[b for b in h if re.fullmatch(pattern,b)]
        if not beams: raise ValueError("No native beams")
        for beam in beams:
            g=h[beam][sub] if sub else h[beam]
            lat,lon=g[latkey],g[lonkey]
            dt=g["delta_time"]
            n=len(lat)
            if lat.shape!=lon.shape or lat.shape!=dt.shape or lat.ndim!=1: raise ValueError("Coordinate/time shape mismatch")
            fields={}
            def visit(name,ds):
                if isinstance(ds,h5py.Dataset) and ds.ndim and ds.shape[0]==n and ds.dtype.kind in "biuf":
                    fields[name]=ds
            g.visititems(visit)
            for name,ds in fields.items():
                db.execute("INSERT OR IGNORE INTO native_field VALUES(?,?,?,?,?,?,?,?)",(product,granule,filename,beam,name,str(ds.dtype),encoded(list(ds.shape)),encoded(attrs(ds))))
            for start in range(0,n,65536):
                stop=min(start+65536,n)
                y,x,t=lat[start:stop],lon[start:stop],dt[start:stop]
                valid=np.isfinite(y)&np.isfinite(x)&np.isfinite(t)&(abs(y)<=90)&(abs(x)<=180)&(t>=window[0])&(t<window[1])
                ii=np.flatnonzero(valid)
                ii=ii[intersects_xy(union,x[ii],y[ii])]
                if not len(ii):continue
                for tid,geom in geoms.items():
                    for i in ii[intersects_xy(geom,x[ii],y[ii])]:
                        j=start+int(i)
                        payload={name:native(ds[j]) for name,ds in fields.items()}
                        db.execute("INSERT OR IGNORE INTO sample VALUES(?,?,?,?,?,?,?,?,?,?,?)",(product,granule,filename,beam,j,-1,tid,float(y[i]),float(x[i]),float(t[i]),encoded(payload)))
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--country",choices=["SV","PA"],required=True)
    p.add_argument("--product",choices=LAYOUTS,required=True)
    p.add_argument("--file",type=Path,required=True)
    p.add_argument("--granule",required=True)
    p.add_argument("--output",required=True)
    p.add_argument("--start",required=True,type=float,help="Native seconds since mission epoch")
    p.add_argument("--end",required=True,type=float)
    p.add_argument("--master-dir",default="mrv/engine")
    a=p.parse_args()
    if a.start>=a.end:raise ValueError("Invalid time window")
    geoms=territories(a.country,a.master_dir)
    sha=hashlib.sha256(json.dumps({k:mapping(v) for k,v in geoms.items()},sort_keys=True).encode()).hexdigest()
    with open_db(a.output,geoms,sha) as db:
        extract(db,a.file,a.product,a.granule,geoms,(a.start,a.end))
        assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
if __name__=="__main__":main()
