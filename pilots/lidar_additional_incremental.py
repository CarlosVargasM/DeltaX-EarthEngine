"""Incremental NASA native extraction; separate database, no changes to ATL08."""
import argparse,hashlib,json,tempfile
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import earthaccess
import h5py
from shapely.geometry import mapping
from territorial_date_download import territories
from lidar_additional_native import extract
from panama_lidar_native import open_db
PRODUCTS={"ATL03":"ATL03","GEDI02_A":"GEDI02_A","GEDI02_B":"GEDI02_B","GEDI04_A":"GEDI_L4A_AGB_Density_V2_1_2056"}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--country",choices=["SV","PA"],required=True)
    p.add_argument("--output",required=True)
    p.add_argument("--master-dir",default="mrv/engine")
    a=p.parse_args()
    geoms=territories(a.country,a.master_dir)
    sha=hashlib.sha256(json.dumps({k:mapping(v) for k,v in geoms.items()},sort_keys=True).encode()).hexdigest()
    start=datetime(2026,12,1,tzinfo=timezone.utc)
    end=datetime.combine(datetime.now(ZoneInfo("America/Santiago")).date(),datetime.min.time(),tzinfo=timezone.utc)
    epoch=datetime(2018,1,1,tzinfo=timezone.utc)
    window=((start-epoch).total_seconds(),(end-epoch).total_seconds())
    failures=0
    with open_db(a.output,geoms,sha) as db:
        for product,short in PRODUCTS.items():
            candidates={}
            for g in geoms.values():
                for item in earthaccess.search_data(short_name=short,bounding_box=tuple(g.bounds),temporal=(start.isoformat(),(end-timedelta(seconds=1)).isoformat()),count=-1):
                    candidates[item["meta"]["concept-id"]]=item
            db.execute("INSERT OR REPLACE INTO search_window VALUES(?,?,?,?,?)",(product,start.date().isoformat(),(end-timedelta(days=1)).date().isoformat(),len(candidates),"in_progress"))
            db.commit()
            errors=0
            for gid,item in candidates.items():
                if db.execute("SELECT 1 FROM granule WHERE product=? AND id=? AND status='processed'",(product,gid)).fetchone():continue
                try:
                    if not earthaccess.login(strategy="environment",persist=False).authenticated:raise RuntimeError("NASA authentication failed")
                    with tempfile.TemporaryDirectory() as tmp:
                        paths=earthaccess.download([item],local_path=tmp)
                        files=[Path(x) for x in paths if h5py.is_hdf5(x)]
                        if not files:raise ValueError("No native HDF5")
                        for path in files:extract(db,path,product,gid,geoms,window)
                    db.execute("INSERT OR REPLACE INTO granule VALUES(?,?,?,?,?,?)",(product,gid,None,None,"processed",None))
                    db.commit()
                except Exception as e:
                    db.rollback();errors+=1
                    print(f"::error::{product} {gid} {type(e).__name__}: {str(e)[:200]}",flush=True)
                    db.execute("INSERT OR REPLACE INTO granule VALUES(?,?,?,?,?,?)",(product,gid,None,None,"error",str(e)))
                    db.commit()
            status="partial_error" if errors else "complete" if candidates else "no_acquisitions"
            db.execute("UPDATE search_window SET status=? WHERE product=? AND start=? AND end=?",(status,product,start.date().isoformat(),(end-timedelta(days=1)).date().isoformat()))
            db.commit();failures+=errors
            print(json.dumps({"product":product,"candidates":len(candidates),"status":status}),flush=True)
        assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
    if failures:raise SystemExit(1)
if __name__=="__main__":main()
