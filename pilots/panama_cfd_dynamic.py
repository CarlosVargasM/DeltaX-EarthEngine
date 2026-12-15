"""Export a standalone interactive Canvas 3D viewer from archived CFD results.
No solver execution, no new EarthEngine requests. Coordinates and vectors in SI."""
import argparse, json, sqlite3, hashlib
from pathlib import Path
import numpy as np

def pack(a, digits=6):
    a=np.asarray(a,dtype=float)
    a=np.nan_to_num(a,nan=0.,posinf=0.,neginf=0.)
    return (a if digits is None else np.round(a,digits)).ravel().tolist()

def export(root,out):
    meta=json.loads((root/'source_provenance.json').read_text())
    with sqlite3.connect((root/'registry.sqlite').resolve().as_uri()+'?mode=ro',uri=True) as c:
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        row=c.execute('SELECT run_id,numerical_acceptance FROM cfd_runs').fetchone()
        assert row and row[1]==1
        assets=c.execute('SELECT relative_path,sha256,bytes FROM cfd_run_assets WHERE run_id=?',(row[0],)).fetchall()
    run=root/'runs'/row[0]
    # Actions artifact paths can flatten the common root; use a unique manifest if necessary.
    if not run.is_dir():
        candidates=list(root.rglob('manifest.json'))
        assert len(candidates)==1
        run=candidates[0].parent
    for name,sha,size in assets:
        p=run/name
        assert p.stat().st_size==size and hashlib.sha256(p.read_bytes()).hexdigest()==sha
    files=sorted(run.glob('frame_*.npz'));assert len(files)>=2
    with np.load(files[0]) as f:
        nz,ny,nx=f['air_mask'].shape
        data=dict(nx=nx,ny=ny,nz=nz,dx=float(f['dx_m']),dz=float(f['dz_m']),bed=pack(f['bed_m']),mask=pack(f['air_mask']),frames=[])
    with np.load(root/'archived_layers.npz') as f:
        data['inside']=pack(f['inside'])
        data['land']=pack(f['landcover'])
        data['historicWater']=pack(f['surface_water'])
    for path in files:
        with np.load(path) as f:
            data['frames'].append(dict(t=float(f['time_s']),wind=pack(f['wind_velocity_m_s']),water=pack(f['water_velocity_m_s'],None),depth=pack(f['water_depth_m'],None),rain=pack(f['rain_kg_kg'],None),fall=pack(f['rain_terminal_velocity_m_s'],None) if 'rain_terminal_velocity_m_s' in f.files else None,precip=pack(f['precipitation_mm_h'],None),temp=pack(f['temperature_K'],4)))
    data['meta']={k:meta.get(k) for k in ['territory','name','selected_hour','weather_reference','weather_is_local','model_assumptions']}
    data['maxWind']=max(float(np.linalg.norm(np.array(f['wind']).reshape(3,-1),axis=0).max()) for f in data['frames'])
    data['maxWater']=max(float(np.linalg.norm(np.array(f['water']).reshape(2,-1),axis=0).max()) for f in data['frames'])
    data['maxRain']=max(max(f['rain']) for f in data['frames'])
    data['maxDepth']=max(max(f['depth']) for f in data['frames'])
    assert data['maxWind']>0
    html=Path(__file__).with_name('panama_cfd_dynamic.html').read_text()
    assert html.count('__CFD_DATA__')==1
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(html.replace('__CFD_DATA__',json.dumps(data,separators=(',',':'),allow_nan=False).replace('<','\\u003c')))
    print('DYNAMIC_VIEW',meta['territory'],out.stat().st_size,'frames',len(files),'wind',data['maxWind'],'water',data['maxWater'],'rain',data['maxRain'],flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();export(a.root,a.out)
