"""Recover only Panama historical meteorology explicitly authorized for 1–5 Oct 2026.
Reuse the existing native NOAA rain and lightning decoders; checkpoints retain gaps."""
import argparse, concurrent.futures as cf, csv, hashlib, io, json, urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from panama_historical_storm_demo import hours, rain_hour, lightning_hour
from panama_live_noaa_precipitation import ISO, save, retrieve, read_json

DATES=tuple(f"2026-10-{d:02d}" for d in range(1,6))
STATIONS=("MPMG","MPPA","MPTO")
TZ=ZoneInfo("America/Panama")
IEM="https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
def rainfall_index(root,date,times,records):
    frames=[f for h in records for f in h.get("frames",[])]
    save(root/"index.json",{"id":"PA-"+date,"country":"PA","local_date":date,
         "timezone":"America/Panama","start":ISO(times[0]),"end_exclusive":ISO(times[-1]+timedelta(hours=1)),
         "title_es":"Observaciones de Panamá "+date,"title_en":"Panama observations "+date,
         "source":"NOAA Enterprise Rain Rate GLB-5", "hours":records,"hours_checked":len(records),
         "hours_expected":len(times),"frames":len(frames),"expected_intervals":len(times)*6,
         "max_mm_h":max((f["statistics"]["max_mm_h"] for f in frames if f["statistics"]["max_mm_h"] is not None),default=None)})
    return len(frames)
def lightning_index(root,date,times,records):
    decoded=sum(h.get("decoded",0) for h in records)
    save(root/"lightning-index.json",{"id":"PA-"+date,"country":"PA","local_date":date,
         "timezone":"America/Panama","start":ISO(times[0]),"end_exclusive":ISO(times[-1]+timedelta(hours=1)),
         "source":"NOAA GOES-19 GLM L2 LCFA","hours":records,"hours_checked":len(records),"hours_expected":len(times),
         "listed":sum((h.get("listed") or 0) for h in records),"decoded":decoded,"expected_granules":len(times)*180,
         "flashes":sum(h.get("flashes",0) for h in records)})
    return decoded
def metar(root,date,times):
    start=datetime.fromisoformat(date).replace(tzinfo=TZ);end=start+timedelta(days=1)
    params=[("network","PA__ASOS")]+[("station",x) for x in STATIONS]+[
        ("data","all"),("year1",start.year),("month1",start.month),("day1",start.day),
        ("year2",end.year),("month2",end.month),("day2",end.day),("tz","America/Panama"),
        ("format","onlycomma"),("latlon","yes"),("elev","yes"),("missing","M"),("trace","T"),
        ("direct","no"),("report_type",3),("report_type",4)]
    url=IEM+"?"+urllib.parse.urlencode(params)
    index=root/"metar-index.json"
    prior=read_json(index,{})
    if prior.get("observations") and prior.get("source_url")==url:
        print(json.dumps({"date":date,"kind":"metar","reused":len(prior["observations"])}));return len(prior["observations"])
    raw=retrieve(url);reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if not reader.fieldnames or not {"station","valid","metar"}.issubset(reader.fieldnames):raise RuntimeError("METAR archive response lacks expected columns")
    result=[]
    for row in reader:
        if row.get("station") not in STATIONS:continue
        try:t=datetime.fromisoformat(row["valid"]).replace(tzinfo=TZ)
        except (ValueError,TypeError):continue
        if not start<=t<end:continue
        # Preserve reported values and original units; M means no reported value, T trace.
        result.append({"time":ISO(t.astimezone(timezone.utc)),"station":row["station"],
                       "fields":{k:(None if v in ("M","") else v) for k,v in row.items() if k is not None and k not in ("station","valid")}})
    result.sort(key=lambda r:(r["time"],r["station"]))
    save(index,{"country":"PA","local_date":date,"timezone":"America/Panama","source":"Iowa Environmental Mesonet historical METAR",
       "source_url":url,"source_sha256":hashlib.sha256(raw).hexdigest(),"stations":list(STATIONS),"observations":result,
       "counts":{s:sum(r["station"]==s for r in result) for s in STATIONS}})
    print(json.dumps({"date":date,"kind":"metar","observations":len(result),"counts":{s:sum(r["station"]==s for r in result) for s in STATIONS}}),flush=True)
    return len(result)
def main():
    p=argparse.ArgumentParser();p.add_argument("--archive",type=Path,required=True);p.add_argument("--date",choices=DATES,required=True);p.add_argument("--kind",choices=["rain","lightning","metar"],required=True);a=p.parse_args()
    root=a.archive/"data/meteorology/events"/a.date;times=hours(a.date);records=[]
    if a.kind=="metar":
        if not metar(root,a.date,times):raise RuntimeError("No station observations received")
        return
    if a.kind=="rain":
        for t in times:
            try:h=rain_hour(root,t)
            except Exception as e:
                rel="rain/"+t.strftime("%Y%m%d%H")+".json";old=read_json(root/rel,{"frames":[]})
                h={"hour":ISO(t),"path":rel,"frames":[{"time":f["time"],"time_end":f["time_end"],"statistics":f["statistics"]} for f in old["frames"]],"listed":old.get("listed"),"errors":[{"error":str(e)}]}
            records.append(h);rainfall_index(root,a.date,times,records)
            print(json.dumps({"date":a.date,"hour":h["hour"],"frames":len(h["frames"]),"listed":h["listed"],"errors":len(h["errors"])}),flush=True)
        total=rainfall_index(root,a.date,times,records)
    else:
        with cf.ProcessPoolExecutor(max_workers=8) as pool:
            for t in times:
                try:h=lightning_hour(root,t,pool)
                except Exception as e:
                    rel="lightning/"+t.strftime("%Y%m%d%H")+".json";old=read_json(root/rel,{"files":[]})
                    h={"hour":ISO(t),"path":rel,"listed":old.get("listed"),"decoded":len(old["files"]),"flashes":sum(len(f["flashes"]) for f in old["files"]),"errors":[{"error":str(e)}]}
                records.append(h);lightning_index(root,a.date,times,records)
        total=lightning_index(root,a.date,times,records)
    print(json.dumps({"date":a.date,"kind":a.kind,"hours":len(records),"decoded":total}),flush=True)
    if not total:raise RuntimeError("No historical observations decoded; missing, not zero")
if __name__=="__main__":main()
