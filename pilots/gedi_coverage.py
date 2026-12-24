"""Read-only GEDI index coverage discovery; no imagery or central SQL changes."""
import argparse, json, os
import ee
from shapely.geometry import mapping
from territorial_date_download import territories

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--country",choices=["SV","PA"],required=True)
    p.add_argument("--master-dir",default="mrv/engine")
    a=p.parse_args()
    ee.Initialize(project=os.environ["GEE_PROJECT_ID"])
    for tid,g in sorted(territories(a.country,a.master_dir).items()):
        region=ee.Geometry(mapping(g))
        for product in ("GEDI02_A_003","GEDI02_B_003"):
            index=ee.FeatureCollection("LARSE/GEDI/"+product+"_INDEX").filterBounds(region)
            tables=index.aggregate_array("table_id").distinct().getInfo()
            print(json.dumps({"territory":tid,"product":product,"candidate_tables":tables,"count":len(tables)}),flush=True)

if __name__=="__main__":
    main()
