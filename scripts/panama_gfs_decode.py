import argparse, pathlib, hashlib, json, math, re
from datetime import datetime,timezone,timedelta
import numpy as np
from eccodes import *
def iso(t):return t.isoformat().replace('+00:00','Z')
def dt(date, time):return datetime.strptime(f'{date:08d}{time:04d}','%Y%m%d%H%M').replace(tzinfo=timezone.utc)
def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,separators=(',',':'),allow_nan=False))
def main():
    p=argparse.ArgumentParser();p.add_argument('raw',type=pathlib.Path);p.add_argument('out',type=pathlib.Path);p.add_argument('--artifact-id',default=None);p.add_argument('--artifact-repository',default='CarlosVargasM/DeltaX-EarthEngine');p.add_argument('--workflow-run',default=None);args=p.parse_args()
    frames=[]
    files=sorted(args.raw.rglob('*.grib2'))
    for path in files:
        sha=hashlib.sha256(path.read_bytes()).hexdigest()
        matches=[]
        with path.open('rb') as f:
            while (g:=codes_grib_new_from_file(f)) is not None:
                try:
                    if codes_get(g,'shortName')!='prate' or codes_get(g,'stepType')!='instant':continue
                    assert codes_get(g,'units')=='kg m**-2 s**-1'
                    nx,ny=int(codes_get(g,'Ni')),int(codes_get(g,'Nj'))
                    lat=np.asarray(codes_get_array(g,'latitudes'));lon=np.asarray(codes_get_array(g,'longitudes'));lon=(lon+180)%360-180
                    values=np.asarray(codes_get_array(g,'values'))
                    assert len(values)==nx*ny==325 and int(codes_get(g,'numberOfMissing'))==0
                    assert np.isfinite(values).all() and (values>=0).all()
                    unique_lat=np.unique(lat);unique_lon=np.unique(lon)
                    assert len(unique_lat)==ny and len(unique_lon)==nx
                    assert np.allclose(np.diff(unique_lat),.25) and np.allclose(np.diff(unique_lon),.25)
                    order=np.lexsort((lon,-lat))
                    v=values[order]
                    r=float(codes_get(g,'referenceValue'));e=int(codes_get(g,'binaryScaleFactor'));d=int(codes_get(g,'decimalScaleFactor'))
                    factor=2.**e*10.**(-d);offset=r*10.**(-d)
                    packed=np.rint((v-offset)/factor).astype('int64')
                    rec=packed*factor+offset
                    assert (packed>=0).all() and np.allclose(v,rec,rtol=1e-10,atol=1e-12),(path.name,e,d,r,float(np.max(np.abs(v-rec))))
                    cycle=dt(int(codes_get(g,'dataDate')),int(codes_get(g,'dataTime')))
                    valid=dt(int(codes_get(g,'validityDate')),int(codes_get(g,'validityTime')))
                    hour=int(codes_get(g,'endStep'));assert valid-cycle==timedelta(hours=hour)
                    rate=rec*3600
                    matches.append({'source':'NOAA GFS 0.25° instantaneous PRATE','country':'PA','kind':'forecast','unit':'mm/h','time':iso(valid),'forecast_initialization':iso(cycle),'forecast_hour':hour,'native_unit':'kg m**-2 s**-1','native_variable':'PRATE','native_step_type':'instant','source_file':path.name,'source_sha256':sha,'native_packing':{'reference_value':r,'binary_scale_factor':e,'decimal_scale_factor':d},'grid':{'north':float(unique_lat[-1]),'west':float(unique_lon[0]),'dlat':.25,'dlon':.25,'rows':ny,'cols':nx,'scale':factor*3600,'offset':offset*3600,'packed':packed.tolist(),'dqf':[0]*(nx*ny),'dqf_meanings':'Derived presence indicator only: 0 = finite decoded forecast value; no NOAA observation DQF supplied'},'statistics':{'valid':int(rate.size),'missing':0,'rainy':int((rate>0).sum()),'max_mm_h':float(rate.max())}})
                finally:codes_release(g)
        assert len(matches)==1,(path.name,len(matches))
        frames.extend(matches)
    frames.sort(key=lambda f:f['forecast_hour'])
    assert frames and len({f['forecast_initialization'] for f in frames})==1
    assert [f['forecast_hour'] for f in frames]==list(range(121))+list(range(123,385,3))
    cycle=frames[0]['forecast_initialization'].replace('-','').replace(':','').replace('T','')[:10]
    # Only file chunking; every native forecast hour and grid value remains accessible.
    manifest={'source':frames[0]['source'],'country':'PA','forecast_initialization':frames[0]['forecast_initialization'],'native_resolution_degrees':.25,'raw_artifact_id':args.artifact_id,'raw_artifact_repository':args.artifact_repository,'raw_workflow_run':args.workflow_run,'frames':[]}
    for start in range(0,len(frames),24):
        part=frames[start:start+24];rel=f'forecast/{cycle}/part-{start//24:02d}.json'
        write(args.out/rel,{'frames':part})
        manifest['frames'].extend({'time':f['time'],'path':rel,'forecast_hour':f['forecast_hour'],'forecast_initialization':f['forecast_initialization'],'statistics':f['statistics']} for f in part)
    write(args.out/'forecast-index.json',manifest)
    print(json.dumps({'cycle':manifest['forecast_initialization'],'frames':len(frames),'native_cells':sum(f['statistics']['valid'] for f in frames),'max_mm_h':max(f['statistics']['max_mm_h'] for f in frames),'parts':math.ceil(len(frames)/24)}))
if __name__=='__main__':main()
