"""Reuse panama_numeric's native-grid acquisition + MRV verified polygons."""
import argparse,json,os,sqlite3
from pathlib import Path
from datetime import datetime,timezone
from shapely.geometry import mapping
from territorial_date_download import territories
from engine.query import initialize
from engine.soil_ecology import SOURCES,DEPTHS,ECO,profile,summarize,ecoregions
import panama_numeric as numeric

def run(out,wanted=None):
    out.mkdir(parents=True,exist_ok=True)
    geoms={**territories("SV","mrv/engine"),**territories("PA","mrv/engine")}
    if wanted:
        unknown=set(wanted)-set(geoms)
        if unknown:raise SystemExit("Not in the master: "+", ".join(sorted(unknown)))
        geoms={k:geoms[k] for k in wanted}
    ee=initialize(os.environ.get("GEE_PROJECT_ID"))
    db=numeric.db_open(str(out/"soil-native.sqlite"))
    if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise RuntimeError("Prior SQL integrity failed")
    prior={}
    snapshot=out/"soil-ecology.json"
    if snapshot.exists():
        previous=json.loads(snapshot.read_text())
        prior={f["properties"]["id"]:f for f in previous.get("features",[])}
    quota=False
    data={"schema_version":1,"created_at":datetime.now(timezone.utc).isoformat(),"scope":sorted(geoms),"sources":{k:{"asset":v[0],"unit":v[1],"factor":v[2],"categorical":v[3],"resolution_m":250,"license":"CC-BY-SA-4.0"} for k,v in SOURCES.items()},"ecoregions_source":{"asset":ECO,"license":"CC-BY-4.0"},"features":[]}
    for tid,g in geoms.items():
        old=db.execute("SELECT geometry FROM territory WHERE id=?",(tid,)).fetchone()
        if old:
            from shapely.geometry import shape
            if not shape(json.loads(old[0])).equals(g):raise RuntimeError("Territory geometry changed: "+tid)
        db.execute("INSERT OR REPLACE INTO territory VALUES(?,?)",(tid,json.dumps(mapping(g))))
        db.commit()
        pt=g.representative_point()
        props={"id":tid,"country":tid[:2],"point":[pt.x,pt.y],"soil":{},"ecoregions":[],"profile":None,"errors":{}}
        old_props=prior.get(tid,{}).get("properties",{})
        props["profile"]=old_props.get("profile")
        props["ecoregions"]=old_props.get("ecoregions",[])
        data["features"].append({"type":"Feature","geometry":mapping(g),"properties":props})
        for source,(asset,_,_,_) in SOURCES.items():
            props["soil"][source]={}
            im=ee.Image(asset)
            for band in (["grtgroup"] if source=="olm_taxonomy" else [f"b{n}" for n in DEPTHS]):
                old_status=db.execute("SELECT status FROM progress WHERE territory=? AND source=? AND asset=? AND band=?",(tid,source,asset,band)).fetchone()
                if old_status==("done",):
                    props["soil"][source][band]=summarize(db,tid,source,band)
                    print("REUSED",tid,source,band,flush=True)
                    continue
                if quota:
                    props["soil"][source][band]={"status":"pending_quota"}
                    continue
                try:
                    db.execute("INSERT OR IGNORE INTO acquisition VALUES(?,?,?,?,?,?)",(source,asset,None,"S",asset,json.dumps({"license":"CC-BY-SA-4.0"})))
                    expected,valid=numeric.fetch_band(db,tid,g,source,asset,im,band)
                    db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,asset,band,"done",expected,valid,None))
                    db.commit()
                    props["soil"][source][band]=summarize(db,tid,source,band)
                    print("DONE",tid,source,band,expected,valid,flush=True)
                except Exception as ex:
                    db.rollback()
                    db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?,?,?,?)",(tid,source,asset,band,"error",None,None,str(ex)[:1000])); db.commit()
                    props["soil"][source][band]={"status":"error"}
                    print("ERROR",tid,source,band,str(ex)[:300],flush=True)
                    if "daily_eecu_usage_time" in str(ex):
                        quota=True
                        props["soil"][source][band]={"status":"pending_quota"}
        if not props["ecoregions"]:
            if quota:props["errors"]["ecoregions"]="pending_quota"
            else:
                try:props["ecoregions"]=ecoregions(ee,mapping(g))
                except Exception as ex:
                    props["errors"]["ecoregions"]=type(ex).__name__
                    if "daily_eecu_usage_time" in str(ex):quota=True
        if props["profile"] is None:
            try:props["profile"]=profile(pt.y,pt.x)
            except Exception as ex:props["errors"]["profile"]=type(ex).__name__
        # Persist completed territories incrementally; never substitute fabricated values.
        data["type"]="FeatureCollection"
        (out/"soil-ecology.json").write_text(json.dumps(data,ensure_ascii=False,allow_nan=False))
    integrity=db.execute("PRAGMA integrity_check").fetchone()[0]
    print("SQL_INTEGRITY",integrity,flush=True)
    if integrity!="ok":raise RuntimeError("SQL integrity failed")
    db.close()
    failures=sum(len(p["properties"]["errors"])+sum(v["status"] in ("error","pending_quota") for s in p["properties"]["soil"].values() for v in s.values()) for p in data["features"])
    print("TERRITORIES",len(data["features"]),"ERRORS",failures,flush=True)
    if failures:raise SystemExit(1)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--territory",action="append",help="Master ID; repeatable. Default: every territory")
    a=p.parse_args();run(a.out,a.territory)
