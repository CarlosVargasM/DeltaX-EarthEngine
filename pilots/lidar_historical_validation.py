import earthaccess, tempfile, json, hashlib, h5py
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from shapely.geometry import mapping
from territorial_date_download import territories
from lidar_additional_native import extract
from panama_lidar_native import open_db
geoms={**territories("PA","mrv/engine"), **territories("SV","mrv/engine")}
end=(datetime.now(ZoneInfo("America/Santiago")).date()-timedelta(days=1)).isoformat()
sha=hashlib.sha256(json.dumps({k:mapping(v) for k,v in geoms.items()},sort_keys=True).encode()).hexdigest()
assert earthaccess.login(strategy="environment",persist=False).authenticated
products={"ATL03":"ATL03","GEDI02_A":"GEDI02_A","GEDI02_B":"GEDI02_B","GEDI04_A":"GEDI_L4A_AGB_Density_V2_1_2056"}
errors={}
for product,short in products.items():
    with open_db("validation/"+product+".sqlite",geoms,sha) as db:
        found=False
        reasons=[]
        candidates={}
        for g in geoms.values():
            for item in earthaccess.search_data(short_name=short,bounding_box=tuple(g.bounds),temporal=("2020-01-01",end),count=-1):
                candidates[item["meta"]["concept-id"]]=item
        print(product,"historical candidates",len(candidates),flush=True)
        for gid,item in candidates.items():
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    paths=earthaccess.download([item],local_path=tmp)
                    files=[Path(p) for p in paths if h5py.is_hdf5(p)]
                    if not files: raise ValueError("No HDF5")
                    for p in files: extract(db,p,product,gid,geoms,(-1e10,1e10))
                    n=db.execute("select count(*) from sample").fetchone()[0]
                    if n:
                        for p in files: extract(db,p,product,gid,geoms,(-1e10,1e10))
                        assert db.execute("select count(*) from sample").fetchone()[0]==n
                        assert db.execute("pragma integrity_check").fetchone()==("ok",)
                        db.commit()
                        print(json.dumps({"product":product,"granule":gid,"samples":n,"duplicate_check":"passed"}),flush=True)
                        found=True
                        break
                    db.rollback()
            except Exception as e:
                db.rollback()
                print(product,gid,type(e).__name__,str(e)[:200],flush=True)
                reasons.append(f"{gid} {type(e).__name__} {str(e)[:120]}")
                if len(reasons)==5: break  # one incomplete granule does not invalidate the product
        if not found: errors[product]=f"{len(candidates)} candidates; "+("; ".join(reasons) or "no sample inside the territories")
for product,reason in errors.items(): print(f"::error::{product} not validated: {reason}",flush=True)
if errors: raise SystemExit(1)
