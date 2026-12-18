"""Authorized GFS Panama only. Reuse the prior complete archive; no repeated cycle downloads."""
import argparse, pathlib, urllib.request, urllib.parse, datetime, json, time
def get(cycle,h):
    day=cycle.strftime('%Y%m%d');hh=cycle.strftime('%H')
    q=dict(file=f'gfs.t{hh}z.pgrb2.0p25.f{h:03d}',lev_surface='on',var_APCP='on',var_PRATE='on',subregion='',leftlon=-83,rightlon=-77,toplat=10,bottomlat=7,dir=f'/gfs.{day}/{hh}/atmos')
    req=urllib.request.Request('https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl?'+urllib.parse.urlencode(q),headers={'User-Agent':'DeltaX-EarthEngine/1.0'})
    with urllib.request.urlopen(req,timeout=90) as r:data=r.read()
    if not data.startswith(b'GRIB') or not data.endswith(b'7777'):raise ValueError('Invalid GRIB response')
    return data
def main():
    p=argparse.ArgumentParser();p.add_argument('--archive',type=pathlib.Path,required=True);p.add_argument('--out',type=pathlib.Path,required=True);args=p.parse_args()
    path=args.archive/'data/meteorology/forecast-index.json';old=json.loads(path.read_text()) if path.exists() else {}
    oldcycle=datetime.datetime.fromisoformat(old['forecast_initialization'].replace('Z','+00:00')) if old.get('forecast_initialization') else None
    now=datetime.datetime.now(datetime.timezone.utc);cycle=now.replace(hour=now.hour//6*6,minute=0,second=0,microsecond=0)
    last=None
    while oldcycle is None or cycle>oldcycle:
        # A complete cycle is only used when the provider exposes its native final lead.
        try:last=get(cycle,384);break
        except Exception as e:
            print(cycle,e,flush=True);cycle-=datetime.timedelta(hours=6)
            if not oldcycle and cycle<now-datetime.timedelta(days=2):raise RuntimeError('No complete GFS cycle available')
    if last is None:
        print('Existing complete cycle remains the newest available:',oldcycle,flush=True);return
    args.out.mkdir(parents=True,exist_ok=True)
    for h in list(range(121))+list(range(123,385,3)):
        for n in range(3):
            try:
                data=last if h==384 else get(cycle,h)
                (args.out/f'gfs-{cycle:%Y%m%d%H}-f{h:03d}.grib2').write_bytes(data);print(h,len(data),flush=True);break
            except Exception:
                if n==2:raise
                time.sleep(10)
        time.sleep(1)
if __name__=='__main__':main()
