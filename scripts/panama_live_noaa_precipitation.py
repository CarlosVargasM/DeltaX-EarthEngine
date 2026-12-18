"""Authorized live NOAA Enterprise Rain Rate ingestion for Panama only.
Native packed RRQPE and DQF are kept for every selected grid cell; no resampling.
"""
import argparse, concurrent.futures as cf, hashlib, json, math, re, tempfile, urllib.request, urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
from netCDF4 import Dataset

BASE = "https://noaa-enterprise-rainrate-pds.s3.amazonaws.com/"
PREFIX = "BLEND/RainRate-Blend-INST/"
PAT = re.compile(r"RRQPE-INST-GLB-5_v\d+r\d+_blend_s(\d{14})\d*_e(\d{14})\d*_c(\d{14})\d*\.nc$")
NS = {"s":"http://s3.amazonaws.com/doc/2006-03-01/"}
# Geographic display extent: Panama and nearby approach areas; not a mask of the national boundary.
WEST, EAST, SOUTH, NORTH = -84.0, -76.0, 6.0, 11.0
ISO = lambda dt: dt.isoformat().replace("+00:00","Z")
def stamp(s):
    return datetime.strptime(s,"%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
def read_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default
def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,separators=(",",":"),allow_nan=False),encoding="utf-8")
    tmp.replace(path)
def retrieve(url):
    req=urllib.request.Request(url,headers={"User-Agent":"DeltaX-EarthEngine NOAA live meteorology/1.0"})
    with urllib.request.urlopen(req,timeout=90) as r:
        return r.read()
def list_hour(t):
    prefix=PREFIX+t.strftime("%Y/%m/%d/%H/")
    root=ET.fromstring(retrieve(BASE+"?"+urllib.parse.urlencode({"list-type":"2","prefix":prefix,"max-keys":1000})))
    out={}
    for item in root.findall("s:Contents",NS):
        key=item.findtext("s:Key",namespaces=NS)
        m=PAT.search(key or "")
        if m:
            start,end,created=map(stamp,m.groups())
            out[ISO(start)]={"key":key,"start":start,"end":end,"created":created,"last_modified":item.findtext("s:LastModified",namespaces=NS)}
    return out
def number_attr(ds,name):
    value=ds.getncattr(name)
    try:return float(value)
    except (ValueError,TypeError):return float(str(value).split()[0])
def unpack_frame(item):
    content=retrieve(BASE+urllib.parse.quote(item["key"],safe="/"))
    sha=hashlib.sha256(content).hexdigest()
    with tempfile.NamedTemporaryFile(suffix=".nc") as f:
        f.write(content);f.flush()
        with Dataset(f.name) as ds:
            rr,dq=ds.variables["RRQPE"],ds.variables["DQF"]
            if tuple(rr.shape)!=(6501,18000) or rr.shape!=dq.shape:
                raise ValueError(f"Unexpected native grid {rr.shape} / {dq.shape}")
            north=number_attr(ds,"geospatial_lat_max")
            west=number_attr(ds,"geospatial_lon_min")
            dlat=number_attr(ds,"geospatial_lat_resolution")
            dlon=number_attr(ds,"geospatial_lon_resolution")
            if not all(math.isclose(a,b,abs_tol=1e-5) for a,b in [(north,70),(west,-180),(dlat,.02),(dlon,.02)]):
                raise ValueError(f"Unexpected NOAA grid: {north},{west},{dlat},{dlon}")
            units=str(rr.getncattr("units")).strip()
            if units.lower().replace(" ","") not in ("mm/h","mm/hr","mmh-1","mmh^-1","mmhour-1","mm/hour","mm/hr."):
                raise ValueError("Unexpected RRQPE unit "+units)
            rows=np.flatnonzero((north-dlat*np.arange(rr.shape[0])>=SOUTH-1e-8)&(north-dlat*np.arange(rr.shape[0])<=NORTH+1e-8))
            cols=np.flatnonzero((west+dlon*np.arange(rr.shape[1])>=WEST-1e-8)&(west+dlon*np.arange(rr.shape[1])<=EAST+1e-8))
            rr.set_auto_maskandscale(False);dq.set_auto_maskandscale(False)
            s=(slice(int(rows[0]),int(rows[-1])+1),slice(int(cols[0]),int(cols[-1])+1))
            raw=np.asarray(rr[s]);quality=np.asarray(dq[s])
            if raw.ndim!=2 or raw.shape!=quality.shape: raise ValueError("RRQPE/DQF shape mismatch")
            scale=float(rr.getncattr("scale_factor"));offset=float(rr.getncattr("add_offset"))
            fill=int(rr.getncattr("_FillValue"))
            decoded=raw.astype(np.float64)*scale+offset
            # NOAA DQF 3 means no data; keep other quality flags explicitly.
            valid=(raw!=fill)&(quality!=3)&np.isfinite(decoded)&(decoded>=0)
            rate=[int(x) if ok else None for x,ok in zip(raw.flat,valid.flat)]
            qc=[int(x) for x in quality.flat]
            good=decoded[valid]
            if not good.size: raise ValueError("No valid rainfall cells in Panama crop")
            meta={"source":"NOAA Enterprise Rain Rate GLB-5","country":"PA","kind":"observed_estimate","unit":"mm/h","time":ISO(item["start"]),"time_end":ISO(item["end"]),"published_at":item["last_modified"],"source_key":item["key"],"source_sha256":sha,
                  "grid":{"north":round(north-dlat*int(rows[0]),8),"west":round(west+dlon*int(cols[0]),8),"dlat":round(dlat,8),"dlon":round(dlon,8),"rows":len(rows),"cols":len(cols),"scale":scale,"offset":offset,"packed":rate,"dqf":qc,"dqf_meanings":str(getattr(dq,"flag_meanings",""))},
                  "statistics":{"valid":int(valid.sum()),"missing":int(valid.size-valid.sum()),"rainy":int((good>0).sum()),"max_mm_h":float(good.max()),"quality_counts":{str(int(k)):int(v) for k,v in zip(*np.unique(quality,return_counts=True))}}}
            print(json.dumps({k:meta[k] for k in ("time","time_end","source_key","published_at","source_sha256","statistics")}),flush=True)
            return meta
def run(archive, now=None):
    root=archive/"data/meteorology";live=root/"precipitation.json";index=root/"precipitation-index.json"
    prior=read_json(index,{"frames":[]})
    old={x["time"]:x for x in prior["frames"]}; prior_status=prior.get("source_check",{})
    now=now or datetime.now(timezone.utc)
    def dt(s):return datetime.fromisoformat(s.replace("Z","+00:00"))
    def floor(t):return t.replace(minute=0,second=0,microsecond=0)
    # Keep the authorized activation boundary; retries cannot silently extend it backwards.
    activation=prior.get("activation") or (min(old) if old else None)
    start=floor(dt(max(old))) if old else floor(now-timedelta(hours=1))
    hours=set();hour=start
    while hour<=now:
        hours.add(hour);hour+=timedelta(hours=1)
    for v in prior_status.get("failed_hours",[]):
        try:hours.add(floor(dt(v["hour"])))
        except (ValueError,KeyError):pass
    for v in prior_status.get("failed_scans",[]):
        try:hours.add(floor(dt(v["time"])))
        except (ValueError,KeyError):pass
    listings={};failed_hours=[]
    for hour in sorted(hours):
        try:listings.update(list_hour(hour))
        except Exception as e:failed_hours.append({"hour":ISO(hour),"error":str(e)})
    eligible=[(k,v) for k,v in sorted(listings.items()) if not activation or k>=activation]
    if activation is None and eligible:
        # On initial activation, only latest available observation, not unrelated history.
        activation=eligible[-1][0];eligible=eligible[-1:]
    pending={v["time"]:v for v in prior_status.get("failed_scans",[]) if v["time"] not in old}
    new=[(k,v) for k,v in eligible if k not in old]
    decoded=0
    # Independent native scans: one unreadable file cannot hold every other observation.
    with cf.ProcessPoolExecutor(max_workers=4) as pool:
        tasks={pool.submit(unpack_frame,item):(k,item) for k,item in reversed(new)}
        for task in cf.as_completed(tasks):
            k,item=tasks[task]
            try:
                frame=task.result()
                rel="frames/"+item["start"].strftime("%Y/%m/%d/%H%M%S")+".json"
                save(root/rel,frame)
                old[frame["time"]]={"time":frame["time"],"path":rel,"source_sha256":frame["source_sha256"],"statistics":frame["statistics"]}
                pending.pop(k,None);decoded+=1
            except Exception as exc:pending[k]={"time":k,"key":item["key"],"error":str(exc)}
    all_frames=sorted(old.values(),key=lambda f:f["time"])
    latest_listed=eligible[-1][1] if eligible else None
    archived=all_frames[-1]["time"] if all_frames else None
    status={"checked_at":ISO(datetime.now(timezone.utc)),"checked_hours":len(hours),"failed_hours":failed_hours,"failed_scans":list(pending.values()),
            "latest_listed":ISO(latest_listed["start"]) if latest_listed else None,
            "latest_listed_end":ISO(latest_listed["end"]) if latest_listed else None,
            "latest_listed_published_at":latest_listed["last_modified"] if latest_listed else None,
            "latest_archived":archived,"new_frames":decoded,"listed_scans":len(eligible)}
    save(index,{"source":"NOAA Enterprise Rain Rate GLB-5","country":"PA","activation":activation,"frames":all_frames,"source_check":status})
    if all_frames:
        newest=dt(archived)
        recent=[v for v in all_frames if dt(v["time"])>=newest-timedelta(hours=2)]
        save(live,{"source":"NOAA Enterprise Rain Rate GLB-5","country":"PA","archive_index":"precipitation-index.json","frames":[read_json(root/v["path"],None) for v in recent]})
    print(json.dumps({"new_frames":decoded,"archive_frames":len(all_frames),"latest":archived,"source_check":status}),flush=True)
    # Explicit failure only when source could not be checked at all or no observations exist.
    # Publish the status and any successful frames even on failure.
    if not all_frames or (not listings and failed_hours):raise RuntimeError("NOAA unavailable; last archived observations retained")
    return status
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--archive",required=True,type=Path);args=ap.parse_args()
    run(args.archive)
if __name__=="__main__":main()
