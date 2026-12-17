"""One-day observed METAR archive for the Panama historical weather demonstration."""
import argparse,csv,io,hashlib,json,urllib.parse
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from panama_live_noaa_precipitation import retrieve,save,ISO
p=argparse.ArgumentParser();p.add_argument("--archive",type=Path,required=True);a=p.parse_args()
params=[("network","PA__ASOS"),("station","MPTO"),("station","MPMG"),("station","MPPA"),("data","all"),("year1","2026"),("month1","9"),("day1","27"),("year2","2026"),("month2","9"),("day2","28"),("tz","America/Panama"),("format","onlycomma"),("latlon","yes"),("elev","yes"),("missing","M"),("trace","T"),("report_type","3"),("report_type","4")]
url="https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?"+urllib.parse.urlencode(params)
raw=retrieve(url);reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
stations={"MPTO":(9.05,-79.3667),"MPMG":(8.9833,-79.5167),"MPPA":(8.9148,-79.5996)}
def value(row,k):
    try:return float(row[k])
    except (KeyError,ValueError,TypeError):return None
rows=[]
for row in reader:
    s=row.get("station")
    if s not in stations:continue
    t=datetime.strptime(row["valid"],"%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("America/Panama")).astimezone(timezone.utc)
    lat,lon=stations[s]
    rows.append({"station":s,"time":ISO(t),"lat":lat,"lon":lon,"wind_direction_deg":value(row,"drct"),"wind_speed_kt":value(row,"sknt"),"wind_gust_kt":value(row,"gust"),"raw_metar":row.get("metar"),"original_fields":row})
if not rows:raise ValueError("No station observations retrieved")
out={"source":"Iowa Environmental Mesonet archive of original METAR observations","url":url,"source_sha256":hashlib.sha256(raw).hexdigest(),"local_date":"2026-09-27","timezone":"America/Panama","records":sorted(rows,key=lambda r:r["time"])}
save(a.archive/"data/meteorology/events/2026-09-27/stations.json",out)
print(json.dumps({"records":len(rows),"station_ids":sorted({r["station"] for r in rows}),"valid_wind_rows":sum(r["wind_speed_kt"] is not None for r in rows)}),flush=True)
