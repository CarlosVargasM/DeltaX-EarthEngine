"""Read-only projection of native SQL for the three public Panama parks.
The SQL remains authoritative; map projection does not replace original observations.
"""
import argparse,json,math,sqlite3
from pathlib import Path
PRODUCTS=("GEDI_L2A_V2","GEDI_L2B_V2","GEDI_L4A_V3","ATL08_V7")
IDS=("PA-PNM-01","PA-ANCON-01","PA-BIOMUSEO-01")
def read(path,product):
    db=sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    try:
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("SQL integrity failed")
        scopes={r["id"]:json.loads(r["geometry"]) for r in db.execute("SELECT * FROM scope")}
        if set(scopes)!=set(IDS):raise ValueError("Scope mismatch")
        searches=[dict(r) for r in db.execute("SELECT * FROM search_window WHERE product=? ORDER BY end DESC",(product,))]
        if not searches or searches[0]["status"] not in ("complete","no_acquisitions"):raise ValueError("Recovery not complete")
        features=[]
        for r in db.execute("""SELECT s.*,g.start,g.end FROM sample s JOIN granule g ON s.product=g.product AND s.granule=g.id
            WHERE s.product=? AND g.status='processed' ORDER BY s.territory,g.start,s.granule,s.beam,s.native_index,s.subindex""",(product,)):
            payload=json.loads(r["payload"])
            # Only unmodified provider fields suitable for a map tooltip, not a validated tree count or biomass total.
            fields={k:v for k,v in payload.items() if k in ("shot_number","rh","agbd","agbd_se","cover","quality_flag","l2b_quality_flag","l4_quality_flag","degrade_flag","predictor_limit_flag","response_limit_flag","canopy/h_canopy","terrain/h_te_best_fit","canopy/can_quality_score","terrain/te_quality_score","msw_flag","cloud_flag_atm","parent_delta_time") or k.endswith("h_canopy_20m") or k.startswith("parent/")}
            features.append({"type":"Feature","geometry":{"type":"Point","coordinates":[r["lon"],r["lat"]]},
                "properties":{"territory":r["territory"],"product":product,"granule":r["granule"],"file":r["file"],"beam":r["beam"],"native_index":r["native_index"],"subindex":r["subindex"],"granule_start":r["start"],"granule_end":r["end"],"delta_time":r["delta_time"],"raw_fields":fields}})
        return scopes,searches,features
    finally:db.close()
def build(root,out):
    records=[]; windows={}; scopes=None
    for p in PRODUCTS:
        g,w,f=read(Path(root)/("panama-native-"+p+".sqlite"),p)
        if scopes is not None and scopes!=g:raise ValueError("Geometry mismatch")
        scopes=g;windows[p]=w;records.extend(f)
    counts={t:{p:{"centers":0,"geosegments_20m":0} for p in PRODUCTS} for t in IDS}
    for f in records:
        a=f["properties"];counts[a["territory"]][a["product"]]["centers" if a["subindex"]<0 else "geosegments_20m"]+=1
    Path(out).write_text(json.dumps({"type":"FeatureCollection","source":"DeltaX-EarthEngine","original_source":"NASA Earthdata","kind":"native_lidar_map_projection","territories":scopes,"search_windows":windows,"counts":counts,"features":records},ensure_ascii=False,allow_nan=False,separators=(",",":")))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",required=True);p.add_argument("--out",required=True);a=p.parse_args();build(a.root,a.out)
