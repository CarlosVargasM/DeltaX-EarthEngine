"""Operational GOES-19 GLM ingestion for the same authorized Panama weather extent."""
import argparse, concurrent.futures as cf, json
from datetime import datetime,timedelta,timezone
from pathlib import Path
from panama_live_noaa_precipitation import read_json,save,ISO
from panama_historical_storm_demo import lightning_hour

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--archive",required=True,type=Path);args=ap.parse_args()
    weather=args.archive/"data/meteorology"
    rain=read_json(weather/"precipitation-index.json",{"frames":[]})
    if not rain["frames"]:raise RuntimeError("No published precipitation interval")
    root=weather/"live-glm";index=root/"index.json"
    prior=read_json(index,{"hours":[]});known={x["hour"]:x for x in prior["hours"]}
    latest=datetime.fromisoformat(rain["frames"][-1]["time"].replace("Z","+00:00")).replace(minute=0,second=0,microsecond=0)
    now=datetime.now(timezone.utc).replace(minute=0,second=0,microsecond=0)
    # Start at the latest available precipitation hour; never re-download unrelated historical dates.
    # On subsequent executions revisit the last hour and fill any actual outage interval.
    start=datetime.fromisoformat(max(known).replace("Z","+00:00")) if known else latest
    start=min(start,latest);t=start
    with cf.ProcessPoolExecutor(max_workers=8) as pool:
        while t<=now:
            h=lightning_hour(root,t,pool)
            known[h["hour"]]=h
            t+=timedelta(hours=1)
    records=sorted(known.values(),key=lambda x:x["hour"])
    save(index,{"country":"PA","source":"NOAA GOES-19 GLM L2 LCFA","hours":records,"listed":sum(x["listed"] for x in records),"decoded":sum(x["decoded"] for x in records),"flashes":sum(x["flashes"] for x in records),"checked_at":ISO(datetime.now(timezone.utc))})
    if not records or not sum(x["decoded"] for x in records):raise RuntimeError("No GLM granules available")
    print(json.dumps({"hours":len(records),"decoded":sum(x["decoded"] for x in records),"flashes":sum(x["flashes"] for x in records)}),flush=True)

if __name__=="__main__":main()
