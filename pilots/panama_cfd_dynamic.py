"""Export a standalone interactive Canvas 3D viewer from archived CFD results.
No solver execution, no new EarthEngine requests. Coordinates and vectors in SI."""
import argparse, json, sqlite3, hashlib, gzip
from pathlib import Path
from itertools import chain
import numpy as np

def pack(a, digits=6, binary=False):
    a=np.asarray(a,dtype=float)
    rounded=np.round(np.nan_to_num(a,nan=0.,posinf=0.,neginf=0.),digits).ravel()
    return rounded if binary else rounded.tolist()

def export(root,out,stream=False,frame_source=None):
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
    manifest=json.loads((run/'manifest.json').read_text())
    expected=int(manifest['diagnostics']['steps'])+1
    frame_names=sorted((name for name,_,_ in assets if name.startswith('frame_') and name.endswith('.npz')),key=lambda n:int(Path(n).stem.split('_')[-1]))
    if frame_source is None:
        for name,sha,size in assets:
            p=run/name
            assert p.stat().st_size==size and hashlib.sha256(p.read_bytes()).hexdigest()==sha
        # The registry may point to an earlier accepted run within a refinement archive.
        # Select the unique complete manifest matching the archived verification target.
        candidates=[]
        for candidate_manifest in root.rglob('manifest.json'):
            m=json.loads(candidate_manifest.read_text())
            frames=sorted(candidate_manifest.parent.glob('frame_*.npz'),key=lambda p:int(p.stem.split('_')[-1]))
            if len(frames)>=2 and [int(p.stem.split('_')[-1]) for p in frames]==list(range(m.get('diagnostics',{}).get('steps',-1)+1)):
                candidates.append((candidate_manifest.parent,frames))
        expected_file=Path('expected-frames.txt')
        if expected_file.exists():
            expected=int(expected_file.read_text())
            candidates=[(p,f) for p,f in candidates if len(f)==expected]
            assert len(candidates)==1, 'Ambiguous or missing complete archived run'
            selected,files=candidates[0]
            assert selected==run, f'Complete archive {selected} differs from verified SQL run {run}; refusing to mix numerical runs'
        else:
            files=sorted(run.glob('frame_*.npz'),key=lambda p:int(p.stem.split('_')[-1]))
        iterator=iter(files)
        expected=len(files)
    else:
        assert stream, 'Checkpoint-backed playback must stream'
        assert [int(Path(n).stem.split('_')[-1]) for n in frame_names]==list(range(expected)), 'Registered CFD index gap'
        for name,sha,size in assets:
            if name not in frame_names:
                p=run/name
                with p.open('rb') as f: assert p.stat().st_size==size and hashlib.file_digest(f,'sha256').hexdigest()==sha
        iterator=iter(frame_source(root,run,assets))
    assert expected>=2
    first=next(iterator)
    files=chain([first],iterator)
    print('CFD_EXPORT_SOURCE',run,expected,flush=True)
    with np.load(first) as f:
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
            frame=dict(t=float(f['time_s']),wind=pack(f['wind_velocity_m_s'],binary=stream),water=pack(f['water_velocity_m_s'],10,binary=stream),depth=pack(f['water_depth_m'],10,binary=stream),rain=pack(f['rain_kg_kg'],10,binary=stream),precip=pack(f['precipitation_mm_h'],binary=stream),temp=pack(f['temperature_K'],4,binary=stream))
        maxima['maxWind']=max(maxima['maxWind'],float(np.linalg.norm(np.asarray(frame['wind']).reshape(3,-1),axis=0).max()))
        maxima['maxWater']=max(maxima['maxWater'],float(np.linalg.norm(np.asarray(frame['water']).reshape(2,-1),axis=0).max()))
        maxima['maxRain']=max(maxima['maxRain'],float(np.max(frame['rain'])))
        maxima['maxDepth']=max(maxima['maxDepth'],float(np.max(frame['depth'])))
        if stream:
            # Preserve the numeric values of the existing export. Binary Float64
            # avoids the large transient UTF-8 JSON strings and boxed JS arrays.
            # Explicit little-endian layout: time, wind, water, depth, rain,
            # precipitation, temperature. The complete grid is retained.
            chunk=frame_dir/f'frame_{i:06d}.f64.gz'
            with gzip.open(chunk,'wb',compresslevel=6) as z:
                z.write(np.asarray([frame['t']],dtype='<f8').tobytes())
                for field in ('wind','water','depth','rain','precip','temp'):
                    z.write(np.asarray(frame[field],dtype='<f8').tobytes())
            data['frames'].append(dict(t=frame['t'],url=chunk.relative_to(out.parent).as_posix(),format='f64le-v1'))
        else:
            data['frames'].append(frame)
    assert len(data['frames'])==expected, 'Incomplete frame source'
    times=np.asarray([f['t'] for f in data['frames']])
    assert np.isfinite(times).all() and np.all(np.diff(times)>0), 'Non-contiguous CFD times'
    if frame_source is not None:
        assert np.isclose(times[0],0) and np.isclose(times[-1],manifest['diagnostics']['simulated_seconds'])
    data.update(maxima)
    data['streamed']=stream
    data['meta']={k:meta.get(k) for k in ['territory','name','selected_hour','weather_reference','weather_is_local','model_assumptions']}
    assert data['maxWind']>0
    html=Path(__file__).with_name('panama_cfd_dynamic.html').read_text()
    assert html.count('__CFD_DATA__')==1
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(html.replace('__CFD_DATA__',json.dumps(data,separators=(',',':'),allow_nan=False).replace('<','\\u003c')))
    print('DYNAMIC_VIEW',meta['territory'],out.stat().st_size,'frames',len(data['frames']),'wind',data['maxWind'],'water',data['maxWater'],'rain',data['maxRain'],flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--stream',action='store_true');a=p.parse_args();export(a.root,a.out,a.stream)
