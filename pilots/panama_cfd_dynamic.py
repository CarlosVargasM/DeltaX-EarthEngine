"""Export a standalone interactive Canvas 3D viewer from archived CFD results.
No solver execution, no new EarthEngine requests. Coordinates and vectors in SI."""
import argparse, json, sqlite3, hashlib, gzip
from pathlib import Path
import numpy as np

def pack(a, digits=6):
    a=np.asarray(a,dtype=float)
    return np.round(np.nan_to_num(a,nan=0.,posinf=0.,neginf=0.),digits).ravel().tolist()

def export(root,out,stream=False):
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
    # The registry may point to an earlier accepted run within a refinement archive.
    # Select the unique complete manifest matching the archived verification target.
    candidates=[]
    for manifest in root.rglob('manifest.json'):
        m=json.loads(manifest.read_text())
        frames=sorted(manifest.parent.glob('frame_*.npz'),key=lambda p:int(p.stem.split('_')[-1]))
        if len(frames)>=2 and [int(p.stem.split('_')[-1]) for p in frames]==list(range(m.get('diagnostics',{}).get('steps',-1)+1)):
            candidates.append((manifest.parent,frames))
    expected_file=Path('expected-frames.txt')
    if expected_file.exists():
        expected=int(expected_file.read_text())
        candidates=[(p,f) for p,f in candidates if len(f)==expected]
        assert len(candidates)==1, 'Ambiguous or missing complete archived run'
        selected,files=candidates[0]
        assert selected==run, f'Complete archive {selected} differs from verified SQL run {run}; refusing to mix numerical runs'
    else:
        files=sorted(run.glob('frame_*.npz'),key=lambda p:int(p.stem.split('_')[-1]))
    assert len(files)>=2
    print('CFD_EXPORT_SOURCE',run,len(files),flush=True)
    with np.load(files[0]) as f:
        nz,ny,nx=f['air_mask'].shape
        data=dict(nx=nx,ny=ny,nz=nz,dx=float(f['dx_m']),dz=float(f['dz_m']),bed=pack(f['bed_m']),mask=pack(f['air_mask']),frames=[])
    with np.load(root/'archived_layers.npz') as f:
        data['inside']=pack(f['inside'])
        data['land']=pack(f['landcover'])
        data['historicWater']=pack(f['surface_water'])
    out.parent.mkdir(parents=True,exist_ok=True)
    frame_dir=out.parent/(out.stem+'_frames')
    if stream: frame_dir.mkdir(parents=True,exist_ok=True)
    maxima=dict(maxWind=0.,maxWater=0.,maxRain=0.,maxDepth=0.)
    for i,path in enumerate(files):
        with np.load(path) as f:
            frame=dict(t=float(f['time_s']),wind=pack(f['wind_velocity_m_s']),water=pack(f['water_velocity_m_s'],10),depth=pack(f['water_depth_m'],10),rain=pack(f['rain_kg_kg'],10),precip=pack(f['precipitation_mm_h']),temp=pack(f['temperature_K'],4))
        maxima['maxWind']=max(maxima['maxWind'],float(np.linalg.norm(np.array(frame['wind']).reshape(3,-1),axis=0).max()))
        maxima['maxWater']=max(maxima['maxWater'],float(np.linalg.norm(np.array(frame['water']).reshape(2,-1),axis=0).max()))
        maxima['maxRain']=max(maxima['maxRain'],max(frame['rain']))
        maxima['maxDepth']=max(maxima['maxDepth'],max(frame['depth']))
        if stream:
            chunk=frame_dir/f'frame_{i:06d}.json.gz'
            with gzip.open(chunk,'wt',encoding='utf-8',compresslevel=6) as z:
                json.dump(frame,z,separators=(',',':'),allow_nan=False)
            data['frames'].append(dict(t=frame['t'],url=chunk.relative_to(out.parent).as_posix()))
        else:
            data['frames'].append(frame)
    data.update(maxima)
    data['streamed']=stream
    data['meta']={k:meta.get(k) for k in ['territory','name','selected_hour','weather_reference','weather_is_local','model_assumptions']}
    assert data['maxWind']>0
    html=Path(__file__).with_name('panama_cfd_dynamic.html').read_text()
    assert html.count('__CFD_DATA__')==1
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(html.replace('__CFD_DATA__',json.dumps(data,separators=(',',':'),allow_nan=False).replace('<','\\u003c')))
    print('DYNAMIC_VIEW',meta['territory'],out.stat().st_size,'frames',len(files),'wind',data['maxWind'],'water',data['maxWater'],'rain',data['maxRain'],flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--stream',action='store_true');a=p.parse_args();export(a.root,a.out,a.stream)
