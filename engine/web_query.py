"""Public-data-only, manual GitHub Actions query. No MRV dependencies."""
import json,os
from pathlib import Path
from engine.query import initialize,search,validate
from engine.monthly import counts
from engine.preview import render

def main():
    p=json.loads(os.environ["QUERY_JSON"])
    if set(p)!={"dataset","bounds","start","end","limit"}:raise ValueError("Unexpected query keys")
    dataset,bounds,start,end,limit=(p[k] for k in ("dataset","bounds","start","end","limit"))
    validate(dataset,bounds,start,end,limit)
    if bounds[2]-bounds[0]>1 or bounds[3]-bounds[1]>1:raise ValueError("Public demo region limited to one degree per side")
    ee=initialize(os.environ["GEE_PROJECT_ID"])
    report=search(ee,dataset,bounds,start,end,limit)
    report["monthly"]=counts(ee,dataset,bounds,start,end)
    out=Path("web-results");out.mkdir(exist_ok=True)
    report["preview_status"]="not_available"
    if report["observations"]:
        row=report["observations"][0]
        available=row["bands"]
        if all(x in available for x in ["B4","B3","B2"]) and dataset=="COPERNICUS/S2_SR_HARMONIZED":
            try:
                (out/"preview.png").write_bytes(render(ee,dataset,row["id"],bounds,["B4","B3","B2"],0,3000))
                report["preview_status"]="generated"
            except Exception as exc:
                report["preview_status"]="processing_error:"+type(exc).__name__
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Query completed. Scenes:",report["total"],"Preview:",report["preview_status"])
if __name__=="__main__":main()
