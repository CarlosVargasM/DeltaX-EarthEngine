"""One authorized historical Panama weather demonstration day; independent from live feed."""
import argparse, concurrent.futures as cf, hashlib, json, math, re, tempfile, urllib.parse
from datetime import datetime,timedelta,timezone
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
from netCDF4 import Dataset,num2date
from panama_live_noaa_precipitation import list_hour,unpack_frame,save,read_json,retrieve,ISO,WEST,EAST,SOUTH,NORTH,NS
from zoneinfo import ZoneInfo
GLM="https://noaa-goes19.s3.amazonaws.com/"

def hours(date):
    start=datetime.fromisoformat(date).replace(tzinfo=ZoneInfo("America/Panama")).astimezone(timezone.utc)
    return [start+timedelta(hours=i) for i in range(24)]
def hourid(t):return t.strftime("%Y%m%d%H")
def rain_hour(root,t):
    path=root/"rain"/(hourid(t)+".json")
    prior=read_json(path,{"frames":[]});old={f["time"]:f for f in prior["frames"]}
    listed=list_hour(t)
    items=[v for k,v in sorted(listed.items()) if k not in old]
    errors=[]
    with cf.ProcessPoolExecutor(max_workers=4) as pool:
        work={pool.submit(unpack_frame,item):item for item in items}
        for task in cf.as_completed(work):
            item=work[task]
            try:
                frame=task.result();old[frame["time"]]=frame
            except Exception as e:errors.append({"key":item["key"],"error":str(e)})
    frames=sorted(old.values(),key=lambda f:f["time"])
    save(path,{"frames":frames,"listed":len(listed),"errors":errors})
    return {"hour":ISO(t),"path":"rain/"+path.name,"frames":[{"time":f["time"],"time_end":f["time_end"],"statistics":f["statistics"]} for f in frames],"listed":len(listed),"errors":errors}
def glm_keys(t):
    prefix=t.strftime("GLM-L2-LCFA/%Y/%j/%H/")
    xml=ET.fromstring(retrieve(GLM+"?"+urllib.parse.urlencode({"list-type":"2","prefix":prefix,"max-keys":1000})))
    return sorted(x.findtext("s:Key",namespaces=NS) for x in xml.findall("s:Contents",NS) if x.findtext("s:Key",namespaces=NS).endswith(".nc"))
def lightning_file(key):
    buf=retrieve(GLM+urllib.parse.quote(key,safe="/"));digest=hashlib.sha256(buf).hexdigest()
    with tempfile.NamedTemporaryFile(suffix=".nc") as tmp:
        tmp.write(buf);tmp.flush()
        with Dataset(tmp.name) as ds:
            def vals(n):return np.ma.asarray(ds.variables[n][:])
            lat,lon=vals("flash_lat"),vals("flash_lon")
            include=np.ma.filled((lat>=SOUTH)&(lat<=NORTH)&(lon>=WEST)&(lon<=EAST),False)
            idx=np.flatnonzero(include)
            obs=[]
            if idx.size:
                time=ds.variables["flash_time_offset_of_first_event"]
                dates=num2date(time[idx],time.units,only_use_cftime_datetimes=False,only_use_python_datetimes=True)
                ids=vals("flash_id");energy=vals("flash_energy");area=vals("flash_area");qual=vals("flash_quality_flag")
                def value(x):
                    return None if np.ma.is_masked(x) or not math.isfinite(float(x)) else float(x)
                for j,i in enumerate(idx):
                    ts=dates[j]
                    if np.ma.is_masked(ts):continue
                    if ts.tzinfo is None:ts=ts.replace(tzinfo=timezone.utc)
                    obs.append({"time":ISO(ts),"lat":float(lat[i]),"lon":float(lon[i]),"flash_id":int(ids[i]),"quality":value(qual[i]),"energy":value(energy[i]),"area":value(area[i]),"energy_unit":str(ds.variables["flash_energy"].units),"area_unit":str(ds.variables["flash_area"].units)})
            return {"key":key,"sha256":digest,"flashes":obs}
def lightning_hour(root,t,pool):
    file=root/"lightning"/(hourid(t)+".json")
    old=read_json(file,{"files":[]})
    known={x["key"]:x for x in old["files"]}
    keys=glm_keys(t)
    work={pool.submit(lightning_file,k):k for k in keys if k not in known}
    errors=[]
    for task in cf.as_completed(work):
        try:res=task.result();known[res["key"]]=res
        except Exception as e:errors.append({"key":work[task],"error":str(e)})
    files=sorted(known.values(),key=lambda f:f["key"])
    flashes=sum(len(x["flashes"]) for x in files)
    save(file,{"source":"NOAA GOES-19 GLM L2 LCFA","hour":ISO(t),"files":files,"listed":len(keys),"errors":errors})
    print(json.dumps({"hour":ISO(t),"listed":len(keys),"decoded":len(files),"flashes":flashes,"errors":len(errors)}),flush=True)
    return {"hour":ISO(t),"path":"lightning/"+file.name,"listed":len(keys),"decoded":len(files),"flashes":flashes,"errors":errors}

def main():
    p=argparse.ArgumentParser();p.add_argument("--archive",type=Path,required=True);p.add_argument("--date",required=True);p.add_argument("--kind",choices=["rain","lightning"],required=True);args=p.parse_args()
    # The user authorized one replay day only. No unrelated archive acquisitions.
    if args.date!="2026-09-27":raise ValueError("Only authorized event date 2026-09-27")
    root=args.archive/"data/meteorology/events"/args.date
    times=hours(args.date);records=[]
    if args.kind=="rain":
        for t in times:
            h=rain_hour(root,t);records.append(h);print(json.dumps({"hour":h["hour"],"frames":len(h["frames"]),"listed":h["listed"],"errors":len(h["errors"])}),flush=True)
        frames=[f for h in records for f in h["frames"]]
        save(root/"index.json",{"id":"PA-2026-09-27","country":"PA","local_date":args.date,"timezone":"America/Panama","start":ISO(times[0]),"end_exclusive":ISO(times[-1]+timedelta(hours=1)),"title_es":"Tormentas en Ciudad de Panamá","title_en":"Panama City storms","reference_url":"https://m.metrolibre.com/nacionales/lluvias-de-este-domingo-provocan-inundaciones-y-caida-de-arboles-en-la-capital-MH26030914","hours":records,"frames":len(frames),"max_mm_h":max((f["statistics"]["max_mm_h"] for f in frames),default=None)})
        if not frames:raise RuntimeError("No historical precipitation received")
    else:
        with cf.ProcessPoolExecutor(max_workers=8) as pool:
            for t in times:records.append(lightning_hour(root,t,pool))
        save(root/"lightning-index.json",{"id":"PA-2026-09-27","country":"PA","source":"NOAA GOES-19 GLM L2 LCFA","hours":records,"listed":sum(h["listed"] for h in records),"decoded":sum(h["decoded"] for h in records),"flashes":sum(h["flashes"] for h in records)})
        if not sum(h["decoded"] for h in records):raise RuntimeError("No historical GLM files decoded")
    print(json.dumps({"date":args.date,"kind":args.kind,"hours":len(records)}),flush=True)
if __name__=="__main__":main()
