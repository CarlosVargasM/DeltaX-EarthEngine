"""Package the authorized Panama 15-day recovery; preserve original SQL partitions."""
import argparse,ast,hashlib,json,os,shutil,sqlite3
from datetime import datetime,timezone
from pathlib import Path
START="2026-12-02"; END="2026-12-16"; EXCLUSIVE="2026-12-17"
IDS={"PA-PNM-01","PA-ANCON-01","PA-BIOMUSEO-01"}
NATIVE=("GEDI_L2A_V2","GEDI_L2B_V2","GEDI_L4A_V3","ATL08_V7")
def sources():
    tree=ast.parse(Path("pilots/panama_numeric.py").read_text())
    return ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="SOURCES" for t in n.targets)))
def iso(stamp):
    return datetime.fromtimestamp(float(stamp)/1000,timezone.utc).isoformat() if stamp is not None else None
def inspect(path,source,kind):
    native=kind=="HDF5";db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True);db.row_factory=sqlite3.Row
    try:
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("SQL integrity failed")
        table="scope" if native else "territory"
        if {r[0] for r in db.execute("SELECT id FROM "+table)}!=IDS:raise ValueError("Unexpected territory scope")
        if native:
            counts=[dict(r) for r in db.execute("SELECT territory,count(*) AS records,sum(subindex>=0) AS geosegments_20m FROM sample WHERE product=? GROUP BY territory",(source,))]
            windows=[dict(r) for r in db.execute("SELECT * FROM search_window WHERE product=?",(source,))]
            if any(w["start"]!=START or w["end"]!=END for w in windows):raise ValueError("Unexpected NASA time window")
            statuses=[dict(r) for r in db.execute("SELECT status,count(*) AS count FROM granule WHERE product=? GROUP BY status",(source,))]
            n=sum(r["records"] for r in counts)
            state=windows[0]["status"] if windows else "not_completed"
            if state=="complete" and n==0:state="no_observations_in_parks"
            return {"status":state,"records":n,"territories":counts,"granule_status":statuses,"search_windows":windows}
        counts=[dict(r) for r in db.execute("SELECT territory,count(*) AS records,sum(valid) AS valid FROM observation WHERE source=? GROUP BY territory",(source,))]
        statuses=[dict(r) for r in db.execute("SELECT territory,status,count(*) AS count,sum(expected) AS expected,sum(valid) AS valid FROM progress WHERE source=? GROUP BY territory,status",(source,))]
        raw=[r[0] for r in db.execute("SELECT stamp FROM acquisition WHERE source=? AND stamp IS NOT NULL",(source,))]
        dates=sorted(iso(s) for s in raw)
        if kind=="C" and any(not START<=s[:10]<=END for s in dates):raise ValueError("Dated acquisition outside authorized UTC range")
        n=sum(r["records"] for r in counts);v=sum(r["valid"] or 0 for r in counts)
        state="partial_error" if any(r["status"]=="error" for r in statuses) else "available" if v else "no_valid_values" if statuses else "not_completed"
        if statuses and all(r["status"]=="no_acquisition" for r in statuses):state="no_acquisition"
        return {"status":state,"records":n,"valid_records":v,"territories":counts,"progress":statuses,"first_acquisition":dates[0] if dates else None,"last_acquisition":dates[-1] if dates else None}
    finally:db.close()
def run(root,out):
    root=Path(root);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    results=[]
    for source,kind,collection in sources()+[(s,"HDF5","NASA Earthdata") for s in NATIVE]:
        name=("panama-native-" if kind=="HDF5" else "panama-")+source+".sqlite"
        record={"source":source,"collection":collection,"kind":kind,"scope":"static_reference" if kind in ("S","L") else "authorized_15_days"}
        path=root/name
        if path.is_file():
            try:
                record.update(inspect(path,source,kind))
                sub=out/("reference" if kind in ("S","L") else "observations");sub.mkdir(exist_ok=True)
                dest=sub/name;shutil.move(path,dest)
                with dest.open("rb") as f:record["sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
                record.update(file=str(dest.relative_to(out)),bytes=dest.stat().st_size)
            except Exception as e:record.update(status="archive_verification_error",error=str(e))
        else:record["status"]="missing_partition"
        results.append(record)
    report={"territories":sorted(IDS),"period_start_utc":START,"period_end_utc_inclusive":END,"period_end_utc_exclusive":EXCLUSIVE,
            "created_utc":datetime.now(timezone.utc).isoformat(),"gee_job_result":os.environ.get("GEE_RESULT"),"nasa_job_result":os.environ.get("NASA_RESULT"),
            "scope":"Only three Panama sites; existing static references separate; no images or invented observations","sources_expected":len(results),"sources":results}
    (out/"manifest.json").write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False))
    print(json.dumps({r["source"]:r["status"] for r in results},ensure_ascii=False))
    if any(r["status"] in ("missing_partition","archive_verification_error","not_completed","partial_error","in_progress") for r in results):raise SystemExit(1)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",required=True);p.add_argument("--out",required=True);a=p.parse_args();run(a.root,a.out)
