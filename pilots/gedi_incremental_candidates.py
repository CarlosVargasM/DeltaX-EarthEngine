"""Discover GEDI granules through NASA CMR, without downloading or modifying SQL."""
import argparse,json
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import earthaccess
from territorial_date_download import territories

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--country",choices=["SV","PA"],required=True)
    p.add_argument("--master-dir",default="mrv/engine")
    a=p.parse_args()
    for tid,g in sorted(territories(a.country,a.master_dir).items()):
        for product in ("GEDI02_A","GEDI02_B","GEDI_L4A_AGB_Density_V2_1_2056"):
            results=earthaccess.search_data(short_name=product,bounding_box=tuple(g.bounds),temporal=("2026-12-01", (datetime.now(ZoneInfo("America/Santiago")).date()-timedelta(days=1)).isoformat()+"T23:59:59"),count=-1)
            ids=sorted({x["meta"]["concept-id"] for x in results})
            print(json.dumps({"territory":tid,"product":product,"candidate_granules":len(ids),"ids":ids}),flush=True)

if __name__=="__main__":
    main()
