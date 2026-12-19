"""Reuse panama_numeric's native-grid acquisition + MRV verified polygons."""
import argparse,json,os,sqlite3
from pathlib import Path
from datetime import datetime,timezone
from shapely.geometry import mapping
from territorial_date_download import territories
from engine.query import initialize
from engine.soil_ecology import SOURCES,DEPTHS,ECO,profile,summarize,ecoregions
import panama_numeric as numeric

def run(out,scope):
    out.mkdir(parents=True,exist_ok=True)
    geoms={**territories("SV","mrv/engine"),**territories("PA","mrv/engine")}
    if scope=="pilot":geoms={k:v for k,v in geoms.items() if k=="SV-05" or k.startswith("PA-")}
    ee=initialize(os.environ.get("GEE_PROJECT_ID"))
    db=numeric.db_open(str(out/"soil-native.sqlite"))
    data={"schema_version":1,"created_at":datetime.now(timezone.utc).isoformat(),"scope":scope,"sources":{k:{"asset":v[0],"unit":v[1],"factor":v[2],"categorical":v[3],"resolution_m":250,"license":"CC-BY-SA-4.0"} for k,v in SOURCES.items()},"ecoregions_source":{"asset":ECO,"license":"CC-BY-4.0"},"features":[]}
    for tid,g in geoms.items():
        db.execute("INSERT OR REPLACE INTO territory VALUES(?,?)",(tid,json.dumps(mapping(g))))
        pt=g.representative_point()
        props={"id":tid,"country":tid[:2],"point":[pt.x,pt.y],"soil":{},"ecoregions":[],"profile":None,"errors":{}}
        data["features"].append({"type":"Feature","geometry":mapping(g),"properties":props})
        for source,(asset,_,_,_) in SOURCES.items():
            props["soil"][source]={}
            im=ee.Image(asset)
            for band in (["grtgroup"] if source=="olm_taxonomy" else [f"b{n}" for n in DEPTHS]):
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
        try:props["ecoregions"]=ecoregions(ee,mapping(g))
        except Exception as ex:props["errors"]["ecoregions"]=type(ex).__name__
        try:props["profile"]=profile(pt.y,pt.x)
        except Exception as ex:props["errors"]["profile"]=type(ex).__name__
        # Persist completed territories incrementally; never substitute fabricated values.
        data["type"]="FeatureCollection"
        (out/"soil-ecology.json").write_text(json.dumps(data,ensure_ascii=False,allow_nan=False))
    integrity=db.execute("PRAGMA integrity_check").fetchone()[0]
    print("SQL_INTEGRITY",integrity,flush=True)
    if integrity!="ok":raise RuntimeError("SQL integrity failed")
    db.close()
    failures=sum(len(p["properties"]["errors"])+sum(v["status"]=="error" for s in p["properties"]["soil"].values() for v in s.values()) for p in data["features"])
    print("TERRITORIES",len(data["features"]),"ERRORS",failures,flush=True)
    if failures:raise SystemExit(1)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--scope",choices=["pilot","all"],default="pilot")
    a=p.parse_args();run(a.out,a.scope)
